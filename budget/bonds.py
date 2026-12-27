"""
Dívida pública (P1.09c; 09 §19-23, §45.7; 24 §24.15): o ocupante do cargo oferece um título, um jogador o compra com dinheiro que já existe, e no vencimento o governo
paga principal e juros ao detentor. Sem caixa, o que falta vira obrigação pendente do governo; nenhum dinheiro é criado.

O título é financiamento, não receita: a venda não reduz o déficit, e os JUROS futuros (dos títulos em aberto e do novo) entram no teto de déficit (24 §24.16).
Limite de endividamento, inadimplência e responsabilidade: `debt.py`. O governante em exercício não compra o título do governo que administra (6.1); as empresas dele não são barradas
por esta regra, e a ligação de quem comprou com quem emitiu é pública.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

from django.db import transaction

from core import clock as game_clock, ticks
from core.timeline import TickKind
from ledger import obligations, services as ledger
from ledger.constants import Nature, ObligationStatus
from ledger.models import Account, Obligation
from ledger.money import competence_day_of, percent_of
from players.models import Player
from players.services import ActionResult

from . import debt, fiscal, params
from .authority import authority_refusal, holder_of
from .constants import BondStatus, DecisionKind, Level
from .govs import account_of, is_int, parse_gov, ref, refuse
from .models import Bond, GovernmentDecision

REFERENCE_KIND, TICK_NAME = "public_bond", "government_debt"
ISSUE_KEYS = frozenset({"government", "principal_cents", "interest_rate", "term_days"})
GOVERNMENT_KINDS = ("union", "state", "municipality")
OPEN = (BondStatus.OFFERED.value, BondStatus.ACTIVE.value, BondStatus.OVERDUE.value)


def purchase_key(bond_id: int) -> str:
    return f"bond:{bond_id}:purchase"


def _rate(value: Any) -> Optional[Decimal]:
    if isinstance(value, (bool, float)) or not isinstance(value, (int, str, Decimal)):
        return None
    try:
        d = Decimal(value)
        return d if d.is_finite() and d >= 0 and d == d.quantize(Decimal("0.000001")) else None
    except InvalidOperation:
        return None


def interest_schedule(level: Level, ident: int) -> List[Tuple[int, int]]:
    """Juros ainda a pagar dos títulos do governo, por dia. O oferecido conta como se fosse vendido hoje: dividir uma emissão em várias não contorna o teto."""
    today = competence_day_of(game_clock.now())
    return [(b.due_day if b.due_day is not None else today + b.term_days, b.interest_cents)
            for b in Bond.objects.filter(level=level.value, territory_id=ident, status__in=OPEN)]


# --- emitir e retirar --------------------------------------------------------------------------------------------------------------------------

def issue_refusal(actor_id: Any, target: Any) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != ISSUE_KEYS or not is_int(target["principal_cents"]) or target["principal_cents"] <= 0 or not is_int(target["term_days"]):
        return refuse("INVALID_PARAMS", expected=sorted(ISSUE_KEYS))
    longest = params.bond_max_term()
    if not params.BOND_MIN_TERM_DAYS <= target["term_days"] <= longest:
        return refuse("INVALID_TERM", min=params.BOND_MIN_TERM_DAYS, max=longest)
    rate, top = _rate(target["interest_rate"]), params.bond_max_rate(target["term_days"])
    if rate is None or rate > top:
        return refuse("INVALID_INTEREST_RATE", max=str(top))
    gov = parse_gov(target["government"])
    if isinstance(gov, ActionResult):
        return gov
    refusal = authority_refusal(actor_id, *gov)
    if refusal is not None:
        return refusal
    level, ident = gov
    if Bond.objects.filter(level=level.value, territory_id=ident, status=BondStatus.OVERDUE.value).exists():
        return refuse("BOND_OVERDUE", government=ref(level, ident))
    refusal = debt.discretionary_refusal(level, ident) or debt.limit_refusal(level, ident, target["principal_cents"] + percent_of(target["principal_cents"], rate))
    if refusal is not None:
        return refusal
    today = competence_day_of(game_clock.now())
    schedule = interest_schedule(level, ident) + [(today + target["term_days"], percent_of(target["principal_cents"], rate))]
    check = fiscal.deficit_check(level, ident, schedule)
    return None if check.allowed else refuse("DEFICIT_CEILING", **check.to_dict())


def issue_bond(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        gov = parse_gov(target.get("government")) if isinstance(target, dict) else None
        if isinstance(gov, tuple):
            Account.objects.select_for_update().get(pk=account_of(*gov).pk)              # serializa as emissões do mesmo governo (teto e atraso)
        refusal = issue_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        (level, ident), now = gov, game_clock.now()
        rate, principal = _rate(target["interest_rate"]), target["principal_cents"]
        interest = percent_of(principal, rate)
        decision = GovernmentDecision.objects.create(kind=DecisionKind.BOND_ISSUED.value, level=level.value, territory_id=ident, actor_id=actor_id, at=now, competence_day=competence_day_of(now),
                                                     data={"principal_cents": principal, "interest_rate": str(rate), "interest_cents": interest, "term_days": target["term_days"]})
        b = Bond.objects.create(level=level.value, territory_id=ident, decision=decision, principal_cents=principal, interest_rate=rate, interest_cents=interest,
                                term_days=target["term_days"], offered_at=now)
        return ActionResult(True, "OK", {"bond": b.pk, "interest_cents": interest, "total_due_cents": principal + interest})


def _bond_id(target: Any) -> Optional[int]:
    return target["bond"] if isinstance(target, dict) and set(target) == {"bond"} and is_int(target["bond"]) and target["bond"] > 0 else None


def withdraw_refusal(actor_id: Any, target: Any) -> Optional[ActionResult]:
    if _bond_id(target) is None:
        return refuse("INVALID_PARAMS", expected=["bond"])
    b = Bond.objects.filter(pk=target["bond"], status=BondStatus.OFFERED.value).first()
    return refuse("BOND_NOT_OFFERED") if b is None else authority_refusal(actor_id, Level(b.level), b.territory_id)


def withdraw_bond(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        b = Bond.objects.select_for_update().filter(pk=_bond_id(target)).first()
        refusal = withdraw_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        b.status, b.closed_at = BondStatus.WITHDRAWN.value, game_clock.now()
        b.save(update_fields=["status", "closed_at"])
        return ActionResult(True, "OK", {"bond": b.pk})


# --- comprar ------------------------------------------------------------------------------------------------------------------------------------------

def buy_refusal(actor_id: Any, target: Any) -> Optional[ActionResult]:
    if _bond_id(target) is None:
        return refuse("INVALID_PARAMS", expected=["bond"])
    b = Bond.objects.filter(pk=target["bond"], status=BondStatus.OFFERED.value).first()
    if b is None:
        return refuse("BOND_NOT_OFFERED")
    if holder_of(Level(b.level), b.territory_id) == actor_id:
        return refuse("OWN_GOVERNMENT_BOND", bond=b.pk)
    now, opens = game_clock.now(), b.offered_at + params.BOND_OFFER_SECONDS
    if now < opens:
        return refuse("BOND_OFFER_TOO_RECENT", bond=b.pk, opens_at=opens, remaining=opens - now)
    available = ledger.available_of(ledger.player_account(actor_id).pk)
    return None if available >= b.principal_cents else refuse("INSUFFICIENT_FUNDS", required=b.principal_cents, available=available)


def buy_bond(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=actor_id))
        b = Bond.objects.select_for_update().filter(pk=_bond_id(target)).first()
        refusal = buy_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        now = game_clock.now()
        b.status, b.holder_id, b.bought_at, b.due_day = BondStatus.ACTIVE.value, actor_id, now, competence_day_of(now) + b.term_days
        b.save(update_fields=["status", "holder", "bought_at", "due_day"])
        paid = ledger.transfer(ledger.player_account(actor_id).pk, account_of(Level(b.level), b.territory_id).pk, b.principal_cents, Nature.BOND_PURCHASE, key=purchase_key(b.pk),
                               reference_kind=REFERENCE_KIND, reference_id=b.pk, at=now)
        if not paid.ok:
            raise RuntimeError(f"compra do título {b.pk}: {paid.code} {paid.detail}")
        return ActionResult(True, "OK", {"bond": b.pk, "due_day": b.due_day, "will_receive_cents": b.principal_cents + b.interest_cents})


# --- vencimento -----------------------------------------------------------------------------------------------------------------------------------------

def _open_due(b: Bond, at: int) -> None:
    debtor, creditor = account_of(Level(b.level), b.territory_id).pk, ledger.player_account(b.holder_id).pk
    for amount, nature, name in ((b.interest_cents, Nature.BOND_INTEREST, "interest"), (b.principal_cents, Nature.BOND_REDEMPTION, "principal")):
        if amount:
            done = obligations.open_obligation(debtor, creditor, amount, nature, key=f"bond:{b.pk}:{name}", reference_kind=REFERENCE_KIND, reference_id=b.pk, at=at, competence_day=b.due_day)
            if not done.ok:
                raise RuntimeError(f"vencimento do título {b.pk}: {done.code} {done.detail}")
    Bond.objects.filter(pk=b.pk).update(status=BondStatus.OVERDUE.value)


def run_daily(at: int) -> Dict[str, Any]:
    """
    Vence os títulos do dia e quita as obrigações abertas dos governos com o caixa que houver, da mais antiga para a mais nova (24 §24.9). Vale para QUALQUER dívida do
    governo: sem isto, um salário político em atraso esperaria a folha seguinte do mesmo pagador. Idempotente por dia.
    """
    day, matured, settled = competence_day_of(at), 0, 0
    with transaction.atomic():
        for b in Bond.objects.select_for_update().filter(status=BondStatus.ACTIVE.value, due_day__lte=day).order_by("pk"):
            _open_due(b, at)
            matured += 1
        debtors = Obligation.objects.filter(status=ObligationStatus.OPEN.value, debtor__kind__in=GOVERNMENT_KINDS).order_by("debtor_id").values_list("debtor_id", flat=True).distinct()
        for debtor in list(debtors):
            done = obligations.settle_obligations(debtor, batch_key=f"government:{day}:{debtor}", at=at)
            if not done.ok:
                raise RuntimeError(f"quitação do governo {debtor}: {done.code} {done.detail}")
            settled += 1
        for b in Bond.objects.select_for_update().filter(status=BondStatus.OVERDUE.value):
            if not Obligation.objects.filter(reference_kind=REFERENCE_KIND, reference_id=str(b.pk), status=ObligationStatus.OPEN.value).exists():
                Bond.objects.filter(pk=b.pk).update(status=BondStatus.REDEEMED.value, closed_at=at)
        tracked = debt.track(at)
    return {"day": day, "matured": matured, "governments_settled": settled, **tracked}


# --- leitura pública (09 §33) ------------------------------------------------------------------------------------------------------------------------------

def view(b: Bond) -> Dict[str, Any]:
    return {"bond": b.pk, "government": ref(Level(b.level), b.territory_id), "principal_cents": b.principal_cents, "interest_rate": str(b.interest_rate), "interest_cents": b.interest_cents,
            "total_due_cents": b.principal_cents + b.interest_cents, "term_days": b.term_days, "due_day": b.due_day, "status": b.status, "holder": b.holder_id, "issuer": b.decision.actor_id, "holder_is_issuer": b.holder_id is not None and b.holder_id == b.decision.actor_id,
            "buyable_at": b.offered_at + params.BOND_OFFER_SECONDS}


def debt_view(level: Level, ident: int) -> Dict[str, Any]:
    rows = list(Bond.objects.filter(level=level.value, territory_id=ident, status__in=OPEN).select_related("decision").order_by("due_day", "pk"))
    owed = [b for b in rows if b.status != BondStatus.OFFERED.value]
    return {"principal_cents": sum(b.principal_cents for b in owed), "interest_cents": sum(b.interest_cents for b in owed), "overdue": sum(b.status == BondStatus.OVERDUE.value for b in owed), "room": debt.room(level, ident).to_dict(), "default_since": debt.default_since(level, ident), "defaults": debt.history(level, ident),
            "bonds": [view(b) for b in rows]}


def offers(limit: int = 200) -> List[Dict[str, Any]]:
    return [view(b) for b in Bond.objects.filter(status=BondStatus.OFFERED.value).select_related("decision").order_by("pk")[:limit]]


def register() -> None:
    ticks.register(ticks.WORLD, TickKind.DAILY, TICK_NAME, priority=75)(lambda tick, ctx: run_daily(tick.at))        # depois das folhas (40-50) e dos contratos (70)
