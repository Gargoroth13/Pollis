"""
Mercado: ofertas de preço fixo das empresas (P1.05b).

Mecanismo aprovado pelo GD em 2026-12-24 (D-02): imposto retido do vendedor, reserva dura do estoque anunciado, recusa de quantidade indisponível (sem entrega parcial),
estorno só administrativo. Preço é decisão do Dono; a alíquota é a da lei em vigor. Anúncio por funcionário espera regra de autorização. A pesquisa fica em `search.py`.

Uma compra é UM ato: pagamento com imposto, saída do estoque, entrada no destino e registro no histórico; ou nada acontece.
Travas: jogador(es) → empresa(s) em ordem crescente → oferta → estoque → contas.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from django.db import transaction
from django.db.models import Sum

from catalog import services as catalog
from catalog.constants import Channel as CatalogChannel
from companies import legal, retail, services as companies, stock, trade
from companies import delegation
from companies.constants import CompanyStatus, CompanyType, StockOperation
from companies.delegation import Permission
from companies.models import Company, StockItem
from core import clock as game_clock
from inventory import services as inventory
from inventory.constants import Operation
from ledger import services as ledger
from ledger.constants import Nature
from players.models import Player
from players.services import ActionResult
from core.prepared import prepared

from . import pricing, recording, rollup, subsidy
from .constants import MAX_QUANTITY, MAX_UNIT_PRICE_CENTS, Channel, OfferStatus
from .models import Offer

PROVIDER, REFERENCE_KIND = "market_offers", "market_offer"


def refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


def _pos(value: Any, limit: int = 2 ** 63 - 1) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value <= limit


@prepared
def _open_units(company_id, product_id):
    return Offer.objects.filter(company_id=company_id, product_id=product_id, status=OfferStatus.OPEN.value).order_by().values_list("remaining")


def _reserved(company_id: int, product_id: int) -> int:
    return sum(n for n, in _open_units(company_id, product_id))


def _supply() -> Dict[int, int]:
    return dict(Offer.objects.filter(status=OfferStatus.OPEN.value).values_list("product_id").annotate(s=Sum("remaining")))


# --- anunciar e retirar --------------------------------------------------------------------------------------------------------------------

def create_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"company", "product", "quantity", "unit_price_cents"} or not _pos(target["company"]) \
            or not isinstance(target["product"], str):
        return refuse("INVALID_PARAMS")
    if not _pos(target["quantity"], MAX_QUANTITY):
        return refuse("INVALID_QUANTITY", max=MAX_QUANTITY)
    if not _pos(target["unit_price_cents"], MAX_UNIT_PRICE_CENTS):
        return refuse("INVALID_PRICE", max=MAX_UNIT_PRICE_CENTS)
    if not Company.objects.filter(pk=target["company"]).exists():
        return refuse("NOT_OWNER", company=target["company"])
    denied = delegation.refusal(actor_id, target["company"], Permission.OFFERS)
    if denied is not None:
        return denied
    product = catalog.get_product(target["product"])
    if product is None:
        return refuse("UNKNOWN_PRODUCT")
    company = Company.objects.get(pk=target["company"])
    channel = CatalogChannel.RETAIL_SALE if company.type == CompanyType.RETAIL.value else CatalogChannel.INTER_COMPANY
    if not catalog.has_channel(product.key, channel):
        return refuse("PRODUCT_NOT_SOLD_HERE", product=product.key, channel=channel.value)
    problem = pricing.price_refusal(product, target["unit_price_cents"])
    if problem is not None:
        return problem
    free = stock.quantity_of(company.pk, product.key) - stock.reserved_of(company.pk, product.pk)
    if target["quantity"] > free:
        return refuse("INSUFFICIENT_STOCK", available=free, required=target["quantity"])
    return None


def create_offer(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        if isinstance(target, dict) and _pos(target.get("company")):
            Company.objects.select_for_update().filter(pk=target["company"]).first()
        refusal = create_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        o = Offer.objects.create(company_id=target["company"], product=catalog.get_product(target["product"]), unit_price_cents=target["unit_price_cents"],
                                 quantity=target["quantity"], remaining=target["quantity"], created_by=actor_id, created_at=game_clock.now())
        delegation.record(actor_id, o.company_id, Permission.OFFERS, "create_offer", reference=o.pk)
        return ActionResult(True, "OK", {"offer": o.pk, "reserved": o.remaining})


def cancel_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"offer"} or not _pos(target["offer"]):
        return refuse("INVALID_PARAMS")
    o = Offer.objects.filter(pk=target["offer"]).first()
    if o is None or o.status != OfferStatus.OPEN.value:
        return refuse("OFFER_NOT_OPEN")
    return delegation.refusal(actor_id, o.company_id, Permission.OFFERS)


def cancel_offer(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        offer = _locked_offer(target)
        refusal = cancel_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        released = offer.remaining
        Offer.objects.filter(pk=offer.pk).update(status=OfferStatus.CANCELLED.value, closed_at=game_clock.now())
        delegation.record(actor_id, offer.company_id, Permission.OFFERS, "cancel_offer", reference=offer.pk)
        return ActionResult(True, "OK", {"offer": offer.pk, "released": released})


def _locked_offer(target: Any, *more_companies: int) -> Optional[Offer]:
    """Trava empresa(s) em ordem e depois a oferta; relê a oferta já travada."""
    o = Offer.objects.filter(pk=target["offer"]).first() if isinstance(target, dict) and _pos(target.get("offer")) else None
    list(Company.objects.select_for_update().filter(pk__in=sorted({*more_companies, *([o.company_id] if o else [])})).order_by("pk"))
    return None if o is None else Offer.objects.select_for_update().get(pk=o.pk)


# --- comprar ---------------------------------------------------------------------------------------------------------------------------------------

def buy_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"offer", "quantity", "buyer"} or not _pos(target["offer"]) or not _pos(target["quantity"], MAX_QUANTITY):
        return refuse("INVALID_PARAMS")
    buyer = target["buyer"]
    if not isinstance(buyer, dict) or set(buyer) != {"kind", "id"} or buyer["kind"] not in ("player", "company") or not _pos(buyer["id"]):
        return refuse("INVALID_PARTY")
    o = Offer.objects.select_related("product", "company").filter(pk=target["offer"]).first()
    if o is None or o.status != OfferStatus.OPEN.value or o.company.status != CompanyStatus.OPERATING.value:
        return refuse("OFFER_NOT_OPEN")
    if target["quantity"] > o.remaining:
        return refuse("QUANTITY_NOT_AVAILABLE", available=o.remaining)          # recusa: nunca entrega parcial sem o comprador pedir
    if o.company.type == CompanyType.RETAIL.value:
        if buyer != {"kind": "player", "id": actor_id}:
            return refuse("RETAIL_SELLS_TO_PLAYERS")
        problem = retail.sale_refusal(o.company_id, o.product.key, target["quantity"])
        capacity = None if problem is not None else retail.capacity_status(o.company_id, game_clock.now() if now is None else now)
        if problem is None and target["quantity"] > capacity["available"]:
            problem = refuse("SALES_CAPACITY_EXCEEDED", requested=target["quantity"], available=capacity["available"])
        account = ledger.player_account(actor_id)
    else:
        denied = delegation.refusal(actor_id, buyer["id"], Permission.PURCHASES, cents=target["quantity"] * o.unit_price_cents) if buyer["kind"] == "company" else refuse("NOT_OWNER")
        if denied is not None:
            return refuse("BUYER_MUST_BE_OWN_COMPANY") if denied.code == "NOT_OWNER" else denied
        if buyer["id"] == o.company_id:
            return refuse("SAME_PARTY")
        problem = trade.purchase_refusal(buyer["id"], o.product.key) or pricing.stripping_refusal(o.product, o.unit_price_cents, ("company", o.company_id), ("company", buyer["id"]))
        account = companies.company_account(buyer["id"])
        buyer_company = Company.objects.get(pk=buyer["id"])
        if problem is None and stock.used_of(buyer["id"]) + target["quantity"] > int(stock.capacity_of(buyer_company.stars).value):
            problem = refuse("STOCK_FULL")
    if problem is not None:
        return problem
    total = target["quantity"] * o.unit_price_cents
    available = ledger.available_of(account.pk)
    if available < total and buyer["kind"] == "player":
        help_ = subsidy.quote(o.product, target["quantity"], o.unit_price_cents, buyer["id"], o.company_id)
        total -= 0 if help_ is None else int(help_.value)
    return None if available >= total else refuse("INSUFFICIENT_FUNDS", required=total, available=available)


class _Undo(Exception):
    def __init__(self, result: ActionResult):
        self.result = result


def _step(result: ActionResult) -> ActionResult:
    if not result.ok:
        raise _Undo(result)
    return result


def buy_offer(actor_id: Any, target: Any) -> ActionResult:
    try:
        with transaction.atomic():
            buyer = target.get("buyer") if isinstance(target, dict) else None
            buyer = buyer if isinstance(buyer, dict) and _pos(buyer.get("id")) else {}
            list(Player.objects.select_for_update().filter(pk=actor_id))
            offer = _locked_offer(target, *([buyer["id"]] if buyer.get("kind") == "company" else []))
            refusal = buy_refusal(actor_id, target)
            if refusal is not None:
                return refusal
            if target["buyer"]["kind"] == "company":
                delegation.record(actor_id, target["buyer"]["id"], Permission.PURCHASES, "buy_offer", cents=target["quantity"] * offer.unit_price_cents, reference=offer.pk)
            return _settle(actor_id, offer, target["quantity"], target["buyer"], game_clock.now(), subsidised=True)
    except _Undo as undo:
        return undo.result


def buy_for_government(account_pk: int, offer_id: int, quantity: int, *, destination: str, category: str = "health") -> ActionResult:
    """
    Compra de uma oferta por um governo, para um serviço público (`destination`: ex. `hospital:12`): estoque, capacidade de venda (no Varejo), imposto e registro iguais aos de
    qualquer venda; nada entra no inventário de ninguém. É função INTERNA do serviço dono, nunca ação de jogador: quem autoriza o gasto é a regra daquele serviço.
    """
    try:
        with transaction.atomic():
            offer = _locked_offer({"offer": offer_id})
            if offer is None or offer.status != OfferStatus.OPEN.value or offer.company.status != CompanyStatus.OPERATING.value:
                return refuse("OFFER_NOT_OPEN")
            if quantity > offer.remaining:
                return refuse("QUANTITY_NOT_AVAILABLE", available=offer.remaining)
            total = quantity * offer.unit_price_cents
            if ledger.available_of(account_pk) < total:
                return refuse("INSUFFICIENT_FUNDS", required=total, available=ledger.available_of(account_pk))
            return _settle(0, offer, quantity, {"kind": "government", "id": account_pk, "destination": destination, "category": category}, game_clock.now())
    except _Undo as undo:
        return undo.result


def _settle(actor_id: int, offer: Offer, quantity: int, buyer: Dict[str, Any], now: int, *, subsidised: bool = False) -> ActionResult:
    key = f"market_offer:{offer.pk}:sale:{offer.sales + 1}"
    offer.remaining, offer.sales = offer.remaining - quantity, offer.sales + 1               # primeiro solta a reserva destas unidades; depois elas saem do estoque
    if offer.remaining == 0:
        offer.status, offer.closed_at = OfferStatus.SOLD_OUT.value, now
    offer.save(update_fields=["remaining", "sales", "status", "closed_at"])
    paid_by_union = subsidy.quote(offer.product, quantity, offer.unit_price_cents, buyer["id"], offer.company_id) if subsidised and buyer["kind"] == "player" else None
    if paid_by_union is not None:                                                           # antes do pagamento, para que quem só alcança o preço reduzido consiga comprar
        _step(subsidy.grant(paid_by_union, buyer["id"], key, (REFERENCE_KIND, offer.pk), now))
    done = deliver(offer.company_id, offer.product, quantity, offer.unit_price_cents, buyer, key=key, reference=(REFERENCE_KIND, offer.pk), actor=actor_id, now=now)
    return ActionResult(True, "OK", {"offer": offer.pk, **done, "remaining": offer.remaining, **({} if paid_by_union is None else {"subsidy_cents": int(paid_by_union.value), "subsidy": paid_by_union})})


def deliver(seller_id: int, product, quantity: int, unit_price: int, buyer: Dict[str, Any], *, key: str, reference: tuple, actor: Optional[int], now: int, uses=()) -> Dict[str, Any]:
    """
    A troca, para oferta e para ordem de compra: pagamento com o imposto do vendedor, saída do estoque (com capacidade de venda, no Varejo), entrada no destino e registro no
    histórico. Quem chama já travou as partes e está numa transação; qualquer recusa desfaz tudo (`_Undo`).
    """
    to_player, to_government = buyer["kind"] == "player", buyer["kind"] == "government"
    payer = buyer["id"] if to_government else (ledger.player_account(buyer["id"]) if to_player else companies.company_account(buyer["id"])).pk
    quality = StockItem.objects.get(company_id=seller_id, product_id=product.pk).quality
    kind, ref = reference
    paid = _step(ledger.post_taxed_payment(payer, companies.company_account(seller_id).pk, quantity * unit_price, nature=Nature.SALE, tax_rate=legal.sales_tax_rate(), territory=legal.tax_city(seller_id), key=key,
                                           reference_kind=kind, reference_id=ref, at=now, operation="market_sale", uses=uses, **({"category": buyer["category"]} if to_government else {})))
    common = dict(key=f"{key}:out", reference_kind=kind, reference_id=ref, at=now)
    from_shop = to_player or (to_government and Company.objects.values_list("type", flat=True).get(pk=seller_id) == CompanyType.RETAIL.value)
    if to_government and not from_shop:
        _step(stock.debit_stock(seller_id, product.key, quantity, operation=StockOperation.SALE, destination=buyer["destination"], **common))
    elif to_government:
        _step(retail.fulfill_sale(seller_id, product.key, quantity, destination=buyer["destination"], **common))
    elif to_player:
        _step(retail.fulfill_sale(seller_id, product.key, quantity, destination=f"player:{buyer['id']}", actor=actor, **common))
        _step(inventory.credit(buyer["id"], product.key, quantity, operation=Operation.PURCHASE, origin=f"company:{seller_id}", key=f"{key}:in", reference_kind=kind, reference_id=ref))
    else:
        _step(stock.debit_stock(seller_id, product.key, quantity, operation=StockOperation.SALE, destination=f"company:{buyer['id']}", **common))
        _step(stock.credit_stock(buyer["id"], product.key, quantity, operation=StockOperation.PURCHASE, origin=f"company:{seller_id}", quality=quality,
                                 **{**common, "key": f"{key}:in"}))
    _step(recording.record_sale(product_key=product.key, quantity=quantity, unit_price_cents=unit_price, buyer_kind=buyer["kind"], buyer_id=buyer["id"], seller_kind="company",
                                seller_id=seller_id, channel=(Channel.RETAIL if from_shop else Channel.INTER_COMPANY).value, ledger_key=key))
    return {"product": product.key, "quantity": quantity, "total_cents": quantity * unit_price, "tax_cents": paid.detail["tax"], "seller_received_cents": paid.detail["net"], "ledger_key": key}


# --- integração ---------------------------------------------------------------------------------------------------------------------------

def _release(company_id: int, now: int) -> None:
    Offer.objects.filter(company_id=company_id, status=OfferStatus.OPEN.value).update(status=OfferStatus.RELEASED.value, closed_at=now)


def register() -> None:
    from insolvency import services as insolvency
    stock.register_reservation_provider(PROVIDER, _reserved)
    rollup.register_supply_provider(PROVIDER, _supply)
    insolvency.register_before_decree(_release)
