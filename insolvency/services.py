"""
Falência e liquidação (design/25 §25.5-25.7). Tudo em tempo de JOGO, no tick diário do mundo, em três passos idempotentes:

  1. DECRETAR: empresa com 30 dias de inadimplência persistente. Demite, encerra contratos (com as multas previstas), para a obra, põe cada ativo
     em leilão público e tira o controle do Dono (`companies.services.owner_of` passa a devolver None).
  2. LEILÕES: três fases de 10 dias, com mínimo de 100%, 75% e 50% do valor de referência (F1/F2). O dinheiro entra na conta da empresa e vai
     direto para a fila de pagamento do 25 §25.4. Sem comprador ao fim do prazo: imóvel ao Município, produto ao estoque da União (F3).
  3. CONCLUIR: sem ativos em leilão, paga o que o caixa permite; o que restar das dívidas é encerrado como PERDA do credor (F10), ou o que sobrar
     do caixa volta ao antigo proprietário (§25.5). A empresa fica arquivada.

Nada cria dinheiro nem destrói bem. Quem não compra: o antigo proprietário e as outras empresas dele (F4). Um lance não reserva dinheiro, como no
leilão de lotes (10 §4.4): o saldo é conferido no lance e no encerramento; se faltar, o ativo segue para a fase seguinte.

LOTES DE LEILÃO (escolha técnica, `DECISOES_PENDENTES.md`): o estoque sai em um lote por produto, inteiro; cada terreno, com o imóvel nele, é um lote.
REFERÊNCIA (D-12): produto → média de 24 h só entre partes não relacionadas; sem ela → preço-base. Imóvel → vendas comparáveis válidas ou avaliação parametrizada; nunca o último preço pago.

COOLDOWN (§25.6): função pura dos eventos públicos (`cooldown_from`); não há saldo guardado para dessincronizar.

PROTOCOLO: jogadores (crescente) → empresas (crescente) → contratos/lotes → contas. Cada empresa é tratada em sua própria transação.
"""
from __future__ import annotations

from decimal import ROUND_CEILING, Decimal
from typing import Callable, Any, Dict, Iterable, List, Optional, Tuple

from django.db import transaction
from django.db.models import Q

from catalog import services as catalog
from companies import architects, construction, finance, jobs, legal, stock, trade
from companies import services as company_services
from companies.constants import CompanyStatus, PositionKind, PositionStatus, StockOperation
from companies.models import Company, Position, StockItem
from contracts import services as contracts
from contracts.models import Contract
from core import clock as game_clock
from core import ticks
from core.timeline import TickKind
from geography.models import Lot
from history import news
from ledger import obligations
from ledger import services as ledger
from ledger.constants import CancelKind, Nature
from ledger.models import Account
from market import recording
from market.reference import valid_reference
from players.models import Player
from players.services import ActionResult
from procurement import services as public_stock
from procurement.constants import PublicStockOperation
from properties import services as properties, valuation
from properties.common import account, authority, lock, parse_party, positive
from properties.constants import OwnerKind

from . import params
from .constants import REFERENCE_KIND, AssetKind, BankruptcyStatus, LotStatus
from .models import (Bankruptcy, CreditorLoss, LiquidationBid, LiquidationLot)

TICK_NAME = "insolvency_daily"
BID_KEYS = frozenset({"lot", "bidder", "amount_cents"})


def _refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


# --- cooldown (§25.6) ---------------------------------------------------------------------------------------------------------

def cooldown_from(events: Iterable[Tuple[int, Optional[int]]], now: int) -> Tuple[int, bool]:
    """
    (segundos restantes, há liquidação pendente?) a partir de (decretada em, concluída em | None) das falências atribuídas ao jogador. Cada conclusão
    soma 30 dias ao saldo; o saldo só corre quando não há liquidação pendente.
    """
    marks: List[Tuple[int, int, int]] = []                              # (instante, ordem, variação de pendentes)
    for decreed, closed in events:
        marks.append((decreed, 1, +1))
        if closed is not None:
            marks.append((closed, 0, -1))
    balance = pending = 0
    previous = None
    for at, _, change in sorted(marks) + [(now, 2, 0)]:
        if at > now:
            break
        if previous is not None and pending == 0:
            balance = max(0, balance - (at - previous))
        pending += change
        balance += params.COOLDOWN_SECONDS_PER_BANKRUPTCY if change < 0 else 0
        previous = at
    return balance, pending > 0


def cooldown_of(player_id: int, now: Optional[int] = None) -> Dict[str, Any]:
    now = game_clock.now() if now is None else now
    remaining, pending = cooldown_from(Bankruptcy.objects.filter(owner_id=player_id).values_list("decreed_at", "closed_at"), now)
    return {"remaining": remaining, "liquidation_pending": pending, "ends_at": None if pending or not remaining else now + remaining}


def founder_check(player_id: int, now: int) -> Optional[ActionResult]:
    state = cooldown_of(player_id, now)
    if state["liquidation_pending"]:
        return _refuse("LIQUIDATION_PENDING", **state)
    return _refuse("BANKRUPTCY_COOLDOWN", **state) if state["remaining"] > 0 else None


# --- 1. decretar -----------------------------------------------------------------------------------------------------------------

def _reference_of_product(product, quantity: int, now: int) -> Tuple[int, str]:
    average, _why = valid_reference(product.pk, now)                    # só vendas entre partes não relacionadas, e em número bastante (D-12)
    if average is not None:
        return max(1, int((average * quantity).to_integral_value(rounding=ROUND_CEILING))), "market_24h"
    if product.base_price is None:
        raise ValueError(f"produto sem preço-base nem mercado: {product.key} (UNSPECIFIED_DESIGN_VALUE)")
    return max(1, int((Decimal(product.base_price) * 100 * quantity).to_integral_value(rounding=ROUND_CEILING))), "base_price"


def _min_bid(reference: int, tranche: int) -> int:
    return max(1, int((Decimal(reference) * params.TRANCHES[tranche][1] / 100).to_integral_value(rounding=ROUND_CEILING)))


def _parties_to_lock(company_id: int) -> Tuple[List[int], List[int]]:
    players = set(Position.objects.filter(company_id=company_id, status=PositionStatus.FILLED.value).values_list("holder_id", flat=True))
    companies = {company_id}
    rows = Contract.objects.filter(Q(party_a_kind="company", party_a_id=company_id) | Q(party_b_kind="company", party_b_id=company_id))
    for c in rows.filter(status__in=("proposed", "active", "defaulted")):
        for kind, entity in ((c.party_a_kind, c.party_a_id), (c.party_b_kind, c.party_b_id)):
            (players if kind == "player" else companies).add(entity)
    return sorted(players), sorted(companies)


_before_decree: List[Callable[[int, int], None]] = []


def register_before_decree(fn: Callable[[int, int], None]) -> None:
    """Outro sistema solta o que prendia da empresa antes da liquidação (as ofertas do Mercado liberam o estoque)."""
    if fn not in _before_decree:
        _before_decree.append(fn)


def decree(company_id: int, now: int) -> Optional[Bankruptcy]:
    """Decreta a falência de UMA empresa que chegou ao prazo. Idempotente: já falida ou já regular → None."""
    with transaction.atomic():
        players, companies = _parties_to_lock(company_id)
        list(Player.objects.select_for_update().filter(pk__in=players).order_by("pk"))
        list(Company.objects.select_for_update().filter(pk__in=companies).order_by("pk"))
        company = Company.objects.get(pk=company_id)
        finance.apply_cash_to_debts(company_id, batch_key=f"bankruptcy:{company_id}:before", at=now)        # última chance: o caixa quita?
        since = finance.default_since(company_id)
        if company.status != CompanyStatus.OPERATING.value or finance.state_for(since, now) is not finance.FinancialState.BANKRUPTCY_DUE:
            return None
        owner_id = Position.objects.get(company_id=company_id, kind=PositionKind.OWNER.value).holder_id
        architects.release_for_bankruptcy(company_id, now)
        for hook in _before_decree:
            hook(company_id, now)
        ended = contracts.terminate_for_bankruptcy(company_id, now)
        staff = jobs.close_all_for_bankruptcy(company_id, now)
        works = construction.cancel_for_bankruptcy(company_id, now)
        released = properties.release_for_bankruptcy(company_id, now)
        Company.objects.filter(pk=company_id).update(status=CompanyStatus.LIQUIDATING.value, operated_until=now)
        bankruptcy = Bankruptcy.objects.create(
            company_id=company_id, owner_id=owner_id, default_since=since, decreed_at=now, deadline_at=now + params.LIQUIDATION_DAYS * params.DAY,
            debts_at_decree=ledger.pending_total(company_services.company_account(company_id).pk),
            detail={"contracts": ended, "staff": staff, "construction_cancelled": works, "left_lot": released["left_lot"]})
        ends = now + params.TRANCHES[0][0] * params.DAY
        for item in StockItem.objects.filter(company_id=company_id, quantity__gt=0).select_related("product").order_by("product__key"):
            reference, source = _reference_of_product(item.product, item.quantity, now)
            LiquidationLot.objects.create(bankruptcy=bankruptcy, kind=AssetKind.STOCK.value, product=item.product, quantity=item.quantity,
                                          reference_cents=reference, reference_source=source, min_bid_cents=_min_bid(reference, 0), ends_at=ends)
        for land_id in released["lots"]:
            reference, source, _why = valuation.value_of(land_id, now)         # mercado válido ou avaliação do terreno com o que há nele; nunca o último preço pago
            LiquidationLot.objects.create(bankruptcy=bankruptcy, kind=AssetKind.PROPERTY.value, land_id=land_id, reference_cents=reference,
                                          reference_source=source, min_bid_cents=_min_bid(reference, 0), ends_at=ends)
        news.company_bankrupt(company_id, company.name, company.stars, now)                    # 12 §12.5: só vira notícia global a de 5★
    return bankruptcy


# --- 2. leilões ------------------------------------------------------------------------------------------------------------------

def bid_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    """Recusas de um lance que só LEEM (a execução usa a mesma, de novo, com tudo travado)."""
    if not positive(actor_id) or not Player.objects.filter(pk=actor_id).exists():
        return _refuse("PLAYER_NOT_FOUND", player=repr(actor_id)[:40])
    if not isinstance(target, dict) or set(target) != BID_KEYS or not positive(target["lot"]) or not positive(target["amount_cents"]):
        return _refuse("INVALID_PARAMS", expected=sorted(BID_KEYS))
    party = parse_party(target["bidder"])
    if isinstance(party, ActionResult):
        return party
    kind, entity_id = party
    refusal = authority(actor_id, kind, entity_id)
    if refusal is not None:
        return refusal
    lot = LiquidationLot.objects.select_related("bankruptcy", "product", "land").filter(pk=target["lot"]).first()
    if lot is None:
        return _refuse("LIQUIDATION_LOT_NOT_FOUND", lot=target["lot"])
    now = game_clock.now() if now is None else now
    if lot.status != LotStatus.OPEN.value or now >= lot.ends_at:
        return _refuse("LIQUIDATION_LOT_CLOSED", status=lot.status, ends_at=lot.ends_at)
    if actor_id == lot.bankruptcy.owner_id:                              # F4: por si ou por qualquer empresa que ele controle
        return _refuse("FORMER_OWNER_CANNOT_BUY", company=lot.bankruptcy.company_id)
    refusal = _buyer_refusal(lot, kind, entity_id)
    if refusal is not None:
        return refusal
    if (lot.top_bidder_kind, lot.top_bidder_id) == (kind.value, entity_id):
        return _refuse("ALREADY_TOP_BIDDER", top_bid_cents=lot.top_bid_cents)
    needed = lot.min_bid_cents if lot.top_bid_cents is None else lot.top_bid_cents + params.MIN_BID_INCREMENT_CENTS
    if target["amount_cents"] < needed:
        return _refuse("BID_TOO_LOW", amount=target["amount_cents"], needed=needed)
    available = ledger.available_of(account(kind, entity_id))
    if available < target["amount_cents"]:
        return _refuse("INSUFFICIENT_FUNDS", amount=target["amount_cents"], available=available)
    return None


def _buyer_refusal(lot: LiquidationLot, kind: OwnerKind, entity_id: int) -> Optional[ActionResult]:
    """Quem pode receber este ativo: imóvel, as regras de elegibilidade do 10; produto, só empresa com uso para ele (02 §4) e com espaço."""
    if lot.kind == AssetKind.PROPERTY.value:
        return properties.eligibility_refusal(kind, entity_id, lot.land)
    if kind is not OwnerKind.COMPANY:
        return _refuse("BUYER_MUST_BE_COMPANY", product=lot.product.key, why="matérias-primas e produtos circulam entre empresas (22 §3)")
    refusal = trade.purchase_refusal(entity_id, lot.product.key)
    if refusal is not None:
        return refusal
    stars = Company.objects.values_list("stars", flat=True).get(pk=entity_id)
    free = int(stock.capacity_of(stars).value) - stock.used_of(entity_id)
    return None if free >= lot.quantity else _refuse("STOCK_FULL", free=free, adding=lot.quantity)


def bid(actor_id: Any, target: Any) -> ActionResult:
    """Dá um lance num ativo da liquidação. Recusas: ver `bid_refusal`."""
    first = bid_refusal(actor_id, target)
    if first is not None:
        return first
    kind, entity_id = parse_party(target["bidder"])
    with transaction.atomic():
        lock(actor_id, [(kind, entity_id)])
        LiquidationLot.objects.select_for_update().filter(pk=target["lot"]).first()
        now = game_clock.now()
        refusal = bid_refusal(actor_id, target, now)
        if refusal is not None:
            return refusal
        lot = LiquidationLot.objects.get(pk=target["lot"])
        lot.bids += 1
        lot.top_bid_cents, lot.top_bidder_kind, lot.top_bidder_id = target["amount_cents"], kind.value, entity_id
        lot.save(update_fields=["bids", "top_bid_cents", "top_bidder_kind", "top_bidder_id"])
        LiquidationBid.objects.create(lot=lot, sequence=lot.bids, tranche=lot.tranche, bidder_kind=kind.value, bidder_id=entity_id,
                                      amount_cents=target["amount_cents"], acted_by=actor_id, at=now)
        return ActionResult(True, "OK", {"lot": lot.pk, "amount_cents": lot.top_bid_cents, "bid": lot.bids, "ends_at": lot.ends_at})


class _SaleFailed(Exception):
    def __init__(self, code: str):
        self.code = code


def _sell(lot: LiquidationLot, company_id: int, now: int) -> str:
    """Entrega o ativo e recebe o dinheiro na conta da empresa falida, tudo ou nada. Levanta `_SaleFailed` se o arrematante não pode honrar."""
    kind, buyer, price = OwnerKind(lot.top_bidder_kind), lot.top_bidder_id, lot.top_bid_cents
    if kind is OwnerKind.COMPANY and company_services.owner_of(buyer) is None:
        raise _SaleFailed("COMPANY_NOT_OPERATING")
    refusal = _buyer_refusal(lot, kind, buyer)
    if refusal is not None:
        raise _SaleFailed(refusal.code)
    payer, seller = account(kind, buyer), company_services.company_account(company_id).pk
    key = f"{REFERENCE_KIND}:{lot.pk}:payment"
    common = dict(key=key, reference_kind=REFERENCE_KIND, reference_id=lot.pk, at=now, category="liquidation", operation="winning_bid")
    if lot.kind == AssetKind.PROPERTY.value:
        paid = ledger.transfer(payer, seller, price, Nature.SALE, **common)                     # venda de imóvel: sem imposto (24 §24.7)
        if not paid.ok:
            raise _SaleFailed(paid.code)
        properties.transfer_liquidated(lot.land_id, (kind, buyer), price, key, lot.pk, now)
        return key
    paid = ledger.post_taxed_payment(payer, seller, price, nature=Nature.SALE, tax_rate=legal.sales_tax_rate(), territory=legal.tax_city(company_id), **common)
    if not paid.ok:
        raise _SaleFailed(paid.code)
    item = StockItem.objects.get(company_id=company_id, product=lot.product)
    for company, delta, operation, origin, destination, suffix in (
            (company_id, -lot.quantity, StockOperation.SALE, f"company:{company_id}", f"company:{buyer}", "out"),
            (buyer, lot.quantity, StockOperation.PURCHASE, f"company:{company_id}", f"company:{buyer}", "in")):
        moved = stock.apply_locked(Company.objects.get(pk=company), lot.product, delta, operation, origin=origin, destination=destination,
                                   key=f"{REFERENCE_KIND}:{lot.pk}:{suffix}", reference_kind=REFERENCE_KIND, reference_id=lot.pk, at=now,
                                   quality=item.quality)
        if not moved.ok:
            raise _SaleFailed(moved.code)
    if price % lot.quantity == 0:                 # o histórico de mercado (17) exige preço unitário inteiro; lote que não divide fica só na liquidação
        recorded = recording.record_sale(product_key=lot.product.key, quantity=lot.quantity, unit_price_cents=price // lot.quantity,
                                         buyer_kind="company", buyer_id=buyer, seller_kind="company", seller_id=company_id, channel="liquidation", ledger_key=key)
        if not recorded.ok:
            raise RuntimeError(f"venda da liquidação recusada pelo histórico de mercado: {recorded.code} {recorded.detail}")
    return key


def _to_public(lot: LiquidationLot, company_id: int, now: int) -> None:
    """F3: sem compensação à empresa. Nada é destruído: muda de dono."""
    if lot.kind == AssetKind.PROPERTY.value:
        properties.transfer_liquidated(lot.land_id, None, 0, "", lot.pk, now)
        return
    item = StockItem.objects.get(company_id=company_id, product=lot.product)
    quality = item.quality
    key = f"{REFERENCE_KIND}:{lot.pk}:public"
    moved = stock.apply_locked(Company.objects.get(pk=company_id), lot.product, -lot.quantity, StockOperation.PUBLIC_TRANSFER, origin=f"company:{company_id}",
                               destination="union_stock", key=key, reference_kind=REFERENCE_KIND, reference_id=lot.pk, at=now)
    if not moved.ok:
        raise RuntimeError(f"estoque da empresa falida mudou durante a liquidação: {moved.code} {moved.detail}")
    public_stock.move_stock(ledger.union_account().pk, lot.product.key, lot.quantity, PublicStockOperation.LIQUIDATION, key=key, reference_kind=REFERENCE_KIND, reference_id=lot.pk, at=now, quality=quality)


def close_lot(lot_id: int, now: int) -> Optional[str]:
    """Encerra a fase vencida de UM ativo: vende, passa à fase seguinte ou entrega ao poder público. Idempotente. Devolve o novo estado."""
    for _ in range(5):
        seen = LiquidationLot.objects.select_related("bankruptcy").filter(pk=lot_id).first()
        if seen is None or seen.status != LotStatus.OPEN.value or seen.ends_at > now:
            return None
        company_id = seen.bankruptcy.company_id
        with transaction.atomic():
            if seen.top_bidder_kind == OwnerKind.PLAYER.value:
                list(Player.objects.select_for_update().filter(pk=seen.top_bidder_id))
            companies = {company_id} | ({seen.top_bidder_id} if seen.top_bidder_kind == OwnerKind.COMPANY.value else set())
            list(Company.objects.select_for_update().filter(pk__in=companies).order_by("pk"))
            if seen.land_id is not None:
                list(Lot.objects.select_for_update().filter(pk=seen.land_id))
            LiquidationLot.objects.select_for_update().get(pk=lot_id)
            lot = LiquidationLot.objects.select_related("bankruptcy", "product", "land").get(pk=lot_id)
            if (lot.top_bidder_kind, lot.top_bidder_id) != (seen.top_bidder_kind, seen.top_bidder_id):
                continue                                                 # um lance entrou entre a leitura e a trava: recomeça
            if lot.status != LotStatus.OPEN.value or lot.ends_at > now:
                return None
            if lot.top_bid_cents is not None:
                try:
                    with transaction.atomic():
                        lot.ledger_key = _sell(lot, company_id, now)
                    lot.status, lot.closed_at = LotStatus.SOLD.value, now
                    lot.save(update_fields=["status", "closed_at", "ledger_key"])
                    finance.apply_cash_to_debts(company_id, batch_key=f"{REFERENCE_KIND}:{lot.pk}:apply", at=now)          # F9
                    return lot.status
                except _SaleFailed:
                    lot.top_bid_cents, lot.top_bidder_kind, lot.top_bidder_id, lot.ledger_key = None, "", None, ""          # os lances ficam no histórico
            if lot.tranche + 1 < len(params.TRANCHES):
                lot.tranche += 1
                lot.min_bid_cents = _min_bid(lot.reference_cents, lot.tranche)
                lot.ends_at = lot.bankruptcy.decreed_at + params.TRANCHES[lot.tranche][0] * params.DAY
            else:
                _to_public(lot, company_id, now)
                lot.status, lot.closed_at = LotStatus.PUBLIC.value, now
            lot.save()
            return lot.status
    raise RuntimeError(f"leilão da liquidação {lot_id} disputado demais para encerrar")


# --- 3. concluir -----------------------------------------------------------------------------------------------------------------

def conclude(bankruptcy_id: int, now: int) -> bool:
    """Encerra a falência quando não há mais ativo em leilão. Idempotente. Falso = ainda não (ou já concluída)."""
    probe = Bankruptcy.objects.get(pk=bankruptcy_id)
    with transaction.atomic():
        Player.objects.select_for_update().get(pk=probe.owner_id)
        Company.objects.select_for_update().get(pk=probe.company_id)
        b = Bankruptcy.objects.select_for_update().get(pk=bankruptcy_id)
        if b.status != BankruptcyStatus.LIQUIDATING.value or b.lots.filter(status=LotStatus.OPEN.value).exists():
            return False
        acc = company_services.company_account(b.company_id).pk
        finance.apply_cash_to_debts(b.company_id, batch_key=f"bankruptcy:{b.company_id}:final", at=now)
        owners = dict((a.pk, (a.kind, a.owner_id)) for a in Account.objects.filter(pk__in=[o.creditor_id for o in obligations.open_obligations(acc)]))
        for ob in obligations.open_obligations(acc):
            left = obligations.remaining(ob)
            kind, entity = owners[ob.creditor_id]
            CreditorLoss.objects.create(bankruptcy=b, obligation_id=ob.pk, creditor_kind=kind, creditor_id=entity, nature=ob.nature, amount=left)
            done = obligations.cancel_obligation(ob.pk, f"bankruptcy:{b.pk}", at=now, kind=CancelKind.BANKRUPTCY)
            if not done.ok:
                raise RuntimeError(f"encerramento da obrigação {ob.pk}: {done.code} {done.detail}")
            b.losses += left
        surplus = ledger.available_of(acc)
        if surplus > 0:
            paid = ledger.transfer(acc, ledger.player_account(b.owner_id).pk, surplus, Nature.REIMBURSEMENT, key=f"bankruptcy:{b.pk}:surplus",
                                   reference_kind="bankruptcy", reference_id=b.pk, at=now, category="liquidation_surplus", operation="return_surplus")
            if not paid.ok:
                raise RuntimeError(f"devolução da sobra da liquidação: {paid.code} {paid.detail}")
            b.returned_to_owner = surplus
        b.status, b.closed_at = BankruptcyStatus.CLOSED.value, now
        b.save()
        Company.objects.filter(pk=b.company_id).update(status=CompanyStatus.ARCHIVED.value)
    return True


# --- tick diário ----------------------------------------------------------------------------------------------------------------

def run_daily(now: int) -> Dict[str, Any]:
    done: Dict[str, Any] = {"decreed": [], "lots": {}, "concluded": []}
    from companies.models import FinancialEpisode
    due = FinancialEpisode.objects.filter(ended_at__isnull=True, started_at__lte=now).order_by("company_id").values_list("company_id", flat=True)
    for company_id in list(due):
        if finance.state_of(company_id, now) is finance.FinancialState.BANKRUPTCY_DUE and decree(company_id, now) is not None:
            done["decreed"].append(company_id)
    for lot_id in list(LiquidationLot.objects.filter(status=LotStatus.OPEN.value, ends_at__lte=now).order_by("id").values_list("pk", flat=True)):
        done["lots"][lot_id] = close_lot(lot_id, now)
    for pk in list(Bankruptcy.objects.filter(status=BankruptcyStatus.LIQUIDATING.value).order_by("id").values_list("pk", flat=True)):
        if conclude(pk, now):
            done["concluded"].append(pk)
    return done


def _daily_tick(tick, ctx) -> None:
    run_daily(tick.at)


def register() -> None:
    finance.register_founder_check("insolvency", founder_check)
    ticks.register(ticks.WORLD, TickKind.DAILY, TICK_NAME, priority=80)(_daily_tick)        # depois da folha (50) e dos contratos (70) do mesmo dia


# --- leitura pública -------------------------------------------------------------------------------------------------------------

def open_lots(limit: int = 200) -> List[Dict[str, Any]]:
    rows = LiquidationLot.objects.filter(status=LotStatus.OPEN.value).select_related("bankruptcy__company", "product").order_by("ends_at", "id")[:limit]
    return [{"lot": r.pk, "company": r.bankruptcy.company_id, "company_name": r.bankruptcy.company.name, "kind": r.kind,
             "product": None if r.product is None else r.product.key, "quantity": r.quantity, "land": r.land_id, "reference_cents": r.reference_cents,
             "reference_source": r.reference_source, "phase": r.tranche + 1, "min_bid_cents": r.min_bid_cents, "top_bid_cents": r.top_bid_cents,
             "ends_at": r.ends_at} for r in rows]


def bankruptcy_view(company_id: int) -> Optional[Dict[str, Any]]:
    """Histórico público e permanente da falência (§25.5)."""
    b = Bankruptcy.objects.filter(company_id=company_id).select_related("company").first()
    if b is None:
        return None
    return {"company": company_id, "name": b.company.name, "stars": b.company.stars, "former_owner": b.owner_id, "status": b.status,
            "default_since": b.default_since, "decreed_at": b.decreed_at, "deadline_at": b.deadline_at, "closed_at": b.closed_at,
            "debts_at_decree": b.debts_at_decree, "losses": b.losses, "returned_to_owner": b.returned_to_owner,
            "raised": sum(x.top_bid_cents for x in b.lots.filter(status=LotStatus.SOLD.value)),
            "assets": list(b.lots.values("kind", "product__key", "quantity", "land_id", "status", "top_bid_cents"))}
