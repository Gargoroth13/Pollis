"""
Ordens de compra com reserva monetária (P1.05c; decisão do GD de 2026-11-27, confirmada em 2026-12-24).

O comprador publica quanto quer e a que preço; o dinheiro inteiro fica RESERVADO na conta dele (`ledger.hold`: continua dele, mas não paga outra coisa). Um vendedor atende por ação
explícita, no todo ou em parte; ninguém casa ordens com ofertas automaticamente. Cancelar devolve o que restou.

  jogador  → pede o que o Varejo vende; só uma loja atende, dentro da capacidade de venda do dia
  empresa  → pede o que ela pode comprar (insumo da receita, mercadoria); só empresa que não é Varejo atende
Na inadimplência não se abre ordem nova (25, F8), e na falência as ordens da empresa são encerradas antes da liquidação.
A mesma pesquisa das ofertas vale aqui (`listing`), com o filtro antes do limite, igual para humanos e Bots.
Travas: jogadores → empresas (ordem crescente) → ordem → estoque → contas.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from django.db import transaction
from django.db.models import F

from catalog import services as catalog
from catalog.constants import Channel as CatalogChannel
from companies import delegation, finance, retail, services as companies, stock, trade
from companies.constants import CompanyStatus, CompanyType
from companies.delegation import Permission
from companies.models import Company
from core import clock as game_clock
from ledger import services as ledger
from ledger.services import HoldUse
from players.models import Player
from players.services import ActionResult

from .constants import MAX_QUANTITY, MAX_UNIT_PRICE_CENTS, OrderStatus
from .models import PurchaseOrder
from . import pricing
from .offers import _pos, _Undo, deliver, refuse

REFERENCE_KIND = "purchase_order"
PAGE_LIMIT = 100


def _account(kind: str, entity_id: int):
    return ledger.player_account(entity_id) if kind == "player" else companies.company_account(entity_id)


# --- publicar e cancelar ---------------------------------------------------------------------------------------------------------------

def create_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"buyer", "product", "quantity", "unit_price_cents"} or not isinstance(target["product"], str):
        return refuse("INVALID_PARAMS")
    buyer = target["buyer"]
    if not isinstance(buyer, dict) or set(buyer) != {"kind", "id"} or buyer["kind"] not in ("player", "company") or not _pos(buyer["id"]):
        return refuse("INVALID_PARTY")
    if not _pos(target["quantity"], MAX_QUANTITY):
        return refuse("INVALID_QUANTITY", max=MAX_QUANTITY)
    if not _pos(target["unit_price_cents"], MAX_UNIT_PRICE_CENTS):
        return refuse("INVALID_PRICE", max=MAX_UNIT_PRICE_CENTS)
    product = catalog.get_product(target["product"])
    if product is None:
        return refuse("UNKNOWN_PRODUCT")
    if buyer["kind"] == "player":
        if buyer["id"] != actor_id:
            return refuse("INVALID_PARTY")
        if not catalog.has_channel(product.key, CatalogChannel.RETAIL_SALE):
            return refuse("PRODUCT_NOT_SOLD_HERE", product=product.key, channel=CatalogChannel.RETAIL_SALE.value)
    else:
        company = Company.objects.filter(pk=buyer["id"], status=CompanyStatus.OPERATING.value).first()
        denied = refuse("NOT_OWNER") if company is None else delegation.refusal(actor_id, company.pk, Permission.PURCHASES, cents=target["quantity"] * target["unit_price_cents"])
        if denied is not None:
            return refuse("BUYER_MUST_BE_OWN_COMPANY") if denied.code == "NOT_OWNER" else denied
        problem = finance.default_refusal(company.pk) or trade.purchase_refusal(company.pk, product.key)
        if problem is not None:
            return problem
    problem = pricing.price_refusal(product, target["unit_price_cents"])
    if problem is not None:
        return problem
    total, available = target["quantity"] * target["unit_price_cents"], ledger.available_of(_account(buyer["kind"], buyer["id"]).pk)
    return None if available >= total else refuse("INSUFFICIENT_FUNDS", required=total, available=available)


def create_order(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=actor_id))
        buyer = target.get("buyer") if isinstance(target, dict) and isinstance(target.get("buyer"), dict) else {}
        if buyer.get("kind") == "company" and _pos(buyer.get("id")):
            list(Company.objects.select_for_update().filter(pk=buyer["id"]))
        refusal = create_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        now, total = game_clock.now(), target["quantity"] * target["unit_price_cents"]
        order = PurchaseOrder.objects.create(buyer_kind=buyer["kind"], buyer_id=buyer["id"], product=catalog.get_product(target["product"]), unit_price_cents=target["unit_price_cents"],
                                             quantity=target["quantity"], remaining=target["quantity"], created_by=actor_id, created_at=now)
        held = ledger.hold(_account(buyer["kind"], buyer["id"]).pk, total, key=f"{REFERENCE_KIND}:{order.pk}", reference_kind=REFERENCE_KIND, reference_id=order.pk, at=now)
        if not held.ok:                                            # o disponível foi conferido sob a trava
            raise RuntimeError(f"reserva da ordem {order.pk}: {held.code} {held.detail}")
        PurchaseOrder.objects.filter(pk=order.pk).update(hold_id=held.detail["hold_id"])
        if order.buyer_kind == "company":
            delegation.record(actor_id, order.buyer_id, Permission.PURCHASES, "create_order", cents=total, reference=order.pk)
        return ActionResult(True, "OK", {"order": order.pk, "reserved_cents": total})


def _controls(actor_id: Any, order: PurchaseOrder) -> bool:
    return order.buyer_id == actor_id if order.buyer_kind == "player" else delegation.refusal(actor_id, order.buyer_id, Permission.PURCHASES) is None


def cancel_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"order"} or not _pos(target["order"]):
        return refuse("INVALID_PARAMS")
    order = PurchaseOrder.objects.filter(pk=target["order"], status=OrderStatus.OPEN.value).first()
    if order is None:
        return refuse("ORDER_NOT_OPEN")
    return None if _controls(actor_id, order) else refuse("NOT_OWNER", order=order.pk)


def cancel_order(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        order = _locked(target)
        refusal = cancel_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        if order.buyer_kind == "company":
            delegation.record(actor_id, order.buyer_id, Permission.PURCHASES, "cancel_order", reference=order.pk)
        return ActionResult(True, "OK", {"order": order.pk, "released_cents": _close(order, OrderStatus.CANCELLED, game_clock.now())})


def _close(order: PurchaseOrder, status: OrderStatus, now: int) -> int:
    released = ledger.release_hold(order.hold_id, at=now)
    PurchaseOrder.objects.filter(pk=order.pk).update(status=status.value, closed_at=now)
    return released.detail["released"]


def _locked(target: Any, *more_companies: int) -> Optional[PurchaseOrder]:
    """Jogador comprador → empresas em ordem → a ordem, relida já travada."""
    order = PurchaseOrder.objects.filter(pk=target["order"]).first() if isinstance(target, dict) and _pos(target.get("order")) else None
    if order is None:
        return None
    if order.buyer_kind == "player":
        list(Player.objects.select_for_update().filter(pk=order.buyer_id))
    ids = {*more_companies, *([order.buyer_id] if order.buyer_kind == "company" else [])}
    list(Company.objects.select_for_update().filter(pk__in=sorted(ids)).order_by("pk"))
    return PurchaseOrder.objects.select_for_update().get(pk=order.pk)


# --- atender ------------------------------------------------------------------------------------------------------------------------------

def fill_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"order", "company", "quantity"} or not _pos(target["order"]) or not _pos(target["company"]) or not _pos(target["quantity"], MAX_QUANTITY):
        return refuse("INVALID_PARAMS")
    order = PurchaseOrder.objects.select_related("product").filter(pk=target["order"], status=OrderStatus.OPEN.value).first()
    if order is None:
        return refuse("ORDER_NOT_OPEN")
    seller = Company.objects.filter(pk=target["company"], status=CompanyStatus.OPERATING.value).first()
    denied = refuse("NOT_OWNER", company=target["company"]) if seller is None else delegation.refusal(actor_id, seller.pk, Permission.SALES)
    if denied is not None:
        return denied
    if target["quantity"] > order.remaining:
        return refuse("QUANTITY_NOT_AVAILABLE", available=order.remaining)
    if order.buyer_kind == "company" and order.buyer_id == seller.pk:
        return refuse("SAME_PARTY")
    is_shop = seller.type == CompanyType.RETAIL.value
    if is_shop != (order.buyer_kind == "player"):
        return refuse("SELLER_NOT_ELIGIBLE", seller_type=seller.type, buyer_kind=order.buyer_kind)
    key = order.product.key
    if is_shop:
        problem = retail.sale_refusal(seller.pk, key, target["quantity"])
        capacity = None if problem is not None else retail.capacity_status(seller.pk, game_clock.now() if now is None else now)
        if problem is None and target["quantity"] > capacity["available"]:
            problem = refuse("SALES_CAPACITY_EXCEEDED", requested=target["quantity"], available=capacity["available"])
    else:
        problem = None if catalog.has_channel(key, CatalogChannel.INTER_COMPANY) else refuse("PRODUCT_NOT_SOLD_HERE", product=key, channel=CatalogChannel.INTER_COMPANY.value)
        buyer = Company.objects.get(pk=order.buyer_id)
        problem = problem or trade.purchase_refusal(buyer.pk, key) or pricing.stripping_refusal(order.product, order.unit_price_cents, ("company", seller.pk), ("company", buyer.pk))
        if problem is None and stock.used_of(buyer.pk) + target["quantity"] > int(stock.capacity_of(buyer.stars).value):
            problem = refuse("STOCK_FULL")
    if problem is not None:
        return problem
    free = stock.quantity_of(seller.pk, key) - stock.reserved_of(seller.pk, order.product_id)
    return None if free >= target["quantity"] else refuse("INSUFFICIENT_STOCK", available=free, required=target["quantity"])


def fill_order(actor_id: Any, target: Any) -> ActionResult:
    """O vendedor entrega `quantity` unidades ao preço da ordem. O pagamento sai da reserva dela."""
    try:
        with transaction.atomic():
            seller = target.get("company") if isinstance(target, dict) else None
            order = _locked(target, *([seller] if _pos(seller) else []))
            refusal = fill_refusal(actor_id, target)
            if refusal is not None:
                return refusal
            now, quantity = game_clock.now(), target["quantity"]
            total = quantity * order.unit_price_cents
            done = deliver(seller, order.product, quantity, order.unit_price_cents, {"kind": order.buyer_kind, "id": order.buyer_id}, key=f"{REFERENCE_KIND}:{order.pk}:fill:{order.fills + 1}",
                           reference=(REFERENCE_KIND, order.pk), actor=actor_id, now=now, uses=(HoldUse(order.hold_id, total),))
            order.remaining, order.fills = order.remaining - quantity, order.fills + 1
            if order.remaining == 0:
                order.status, order.closed_at = OrderStatus.FILLED.value, now
            order.save(update_fields=["remaining", "fills", "status", "closed_at"])
            delegation.record(actor_id, seller, Permission.SALES, "fill_order", reference=order.pk)
            return ActionResult(True, "OK", {"order": order.pk, **done, "remaining": order.remaining})
    except _Undo as undo:
        return undo.result


# --- ler ----------------------------------------------------------------------------------------------------------------------------------------

def listing(*, buyer_kind: Optional[str] = None, products: Optional[List[str]] = None, min_price: Optional[int] = None, exclude_companies=(), limit: int = PAGE_LIMIT) -> List[Dict[str, Any]]:
    """Ordens abertas, da que paga mais para a que paga menos. Pública: diz o que se pede e a que preço, não quem é a pessoa."""
    rows = PurchaseOrder.objects.filter(status=OrderStatus.OPEN.value).select_related("product")
    if buyer_kind is not None:
        rows = rows.filter(buyer_kind=buyer_kind)
    if products is not None:
        rows = rows.filter(product__key__in=products)
    if min_price is not None:
        rows = rows.filter(unit_price_cents__gte=min_price)
    if exclude_companies:
        rows = rows.exclude(buyer_kind="company", buyer_id__in=list(exclude_companies))
    return [{"order": o.pk, "buyer_kind": o.buyer_kind, "company": o.buyer_id if o.buyer_kind == "company" else None, "product": o.product.key, "product_name": o.product.name,
             "unit_price_cents": o.unit_price_cents, "remaining": o.remaining, "created_at": o.created_at} for o in rows.order_by("-unit_price_cents", "created_at", "pk")[:min(limit, PAGE_LIMIT)]]


def own(kind: str, ids) -> List[PurchaseOrder]:
    return list(PurchaseOrder.objects.filter(status=OrderStatus.OPEN.value, buyer_kind=kind, buyer_id__in=list(ids)).select_related("product").order_by("pk"))


# --- integração -----------------------------------------------------------------------------------------------------------------------------------

def _release(company_id: int, now: int) -> None:
    for order in PurchaseOrder.objects.select_for_update().filter(buyer_kind="company", buyer_id=company_id, status=OrderStatus.OPEN.value).order_by("pk"):
        _close(order, OrderStatus.RELEASED, now)


def reserved_mismatch() -> List[Dict[str, Any]]:
    """Auditoria: o que resta reservado é exatamente o que falta comprar."""
    bad = PurchaseOrder.objects.filter(status=OrderStatus.OPEN.value).exclude(hold__status="active", hold__amount=F("remaining") * F("unit_price_cents"))
    closed = PurchaseOrder.objects.exclude(status=OrderStatus.OPEN.value).filter(hold__status="active")
    return [{"order": o.pk, "status": o.status} for o in (*bad, *closed)]


def register() -> None:
    from insolvency import services as insolvency
    insolvency.register_before_decree(_release)
