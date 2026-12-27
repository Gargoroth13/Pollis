"""
Exército e Milícias, primeira fatia (P1.17a; design/19 §19.1–19.4, §19.7, §19.9, §19.37–19.38): pessoal, hierarquia, soldo, organização, banco e sucessão.

Melhorias, produção, Requisição Especial e treinamento: `supply`. Ações, mobilização e resolução: `operations`. Travas: jogador(es) em ordem → quartel/milícia → contas (o protocolo do projeto).
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional
from core.readscope import memo, steady

from django.db import transaction
from django.db.models import Count, Q

from companies import finance, jobs, legal, payroll
from companies.constants import CompanyStatus, PositionKind
from companies.models import Position
from core import clock as game_clock, ticks
from core.timeline import TickKind
from geography.models import City, Lot
from ledger import remuneration, services as ledger
from ledger.constants import AccountKind, Nature, Policy
from ledger.money import competence_day_of
from players.models import Player
from players.services import ActionResult
from schools import staff as school_staff
from politics import rules as politics, services as politics_services
from politics.constants import Office
from core.prepared import first, prepared

from budget import debt
from budget.constants import Level

from . import params
from .constants import DischargeReason, Facility, LeaderChange, MembershipEnd, ParticipantStatus, Rank, RequestStatus, SideName
from .models import Barracks, JoinRequest, LeadershipEvent, Membership, Militia, Participant, RankChange, Soldier

PROVIDER, PAY_TICK = "military", "military_pay"


def refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


def _is_id(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value < 2 ** 63


def _params(target: Any, *keys: str) -> bool:
    return isinstance(target, dict) and set(target) == set(keys)


def _lock_players(ids: Iterable[int]) -> None:
    list(Player.objects.select_for_update().filter(pk__in=sorted(set(ids))).order_by("pk"))


# --- Exército: leitura ----------------------------------------------------------------------------------------------------------------------

@prepared
def _soldier(player_id):
    return Soldier.objects.select_related("barracks__city").filter(player_id=player_id, ended_at__isnull=True)[:1]


@prepared
def _membership(player_id):
    return Membership.objects.select_related("militia").filter(player_id=player_id, ended_at__isnull=True)[:1]


@steady
def soldier_of(player_id: int) -> Optional[Soldier]:
    return first(_soldier(player_id))


def commander(rank: Rank, territory: int = 0) -> Optional[Soldier]:
    """O titular do posto: Marechal (país), General (Estado) ou Capitão (cidade)."""
    rows = Soldier.objects.filter(rank=rank.value, ended_at__isnull=True)
    if rank is Rank.GENERAL:
        rows = rows.filter(barracks__city__state_id=territory)
    elif rank is Rank.CAPTAIN:
        rows = rows.filter(barracks__city_id=territory)
    return rows.first()


def pay_of(rank: Rank) -> int:
    """Soldo diário devido, em centavos: W × multiplicador da patente (19.1; 11 §11.1.0). Os limites S e T são aplicados na liquidação."""
    return legal.minimum_wage() * params.RANK_MULTIPLIER[rank]


def daily_payroll_cents() -> int:
    counts = dict(Soldier.objects.filter(ended_at__isnull=True).values_list("rank").annotate(n=Count("pk")))
    return sum(pay_of(Rank(r)) * n for r, n in counts.items())


def committed(player_id: int) -> bool:
    """O jogador está comprometido com uma ação em curso (19.33)?"""
    from . import operations
    return bool(operations.active()) and operations.participation_of(player_id) is not None


def member_cap(m: Militia) -> int:
    return params.FACILITY[Facility.HQ][m.hq]


def operationally_eligible(soldier: Soldier, now: Optional[int] = None) -> Dict[str, Any]:
    """Condições de prontidão (19.4, 19.14): 30 dias de serviço, Saúde mínima, não hospitalizado e fora de outra ação. O alcance depende de quem comanda (`operations`)."""
    now = game_clock.now() if now is None else now
    checks = {"service": now - soldier.enlisted_at >= params.MIN_SERVICE_SECONDS,
              "health": Player.objects.filter(pk=soldier.player_id, health__gte=params.MIN_HEALTH).exists(),
              "not_hospitalized": not Player.objects.filter(pk=soldier.player_id, hospitalized_until__gt=now).exists(), "not_in_operation": not committed(soldier.player_id)}
    return {"eligible": all(checks.values()), "checks": checks}


# --- Exército: vagas, entrada e saída ---------------------------------------------------------------------------------------------------------------

def vacancies_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not _params(target, "barracks", "quantity") or not _is_id(target["barracks"]) or not isinstance(target["quantity"], int) or isinstance(target["quantity"], bool) \
            or not 0 <= target["quantity"] <= 100_000:
        return refuse("INVALID_PARAMS")
    if politics.holder(Office.PRESIDENT) != player_id:
        return refuse("NOT_PRESIDENT")                              # 19.1.1: Exército federal; o orçamento é do Presidente
    if not Barracks.objects.filter(pk=target["barracks"]).exists():
        return refuse("BARRACKS_NOT_FOUND", barracks=target["barracks"])
    open_elsewhere = sum(Barracks.objects.exclude(pk=target["barracks"]).values_list("vacancies", flat=True))
    cost = daily_payroll_cents() + (open_elsewhere + target["quantity"]) * pay_of(Rank.SOLDIER)
    now = game_clock.now() if now is None else now
    if target["quantity"]:                                                                   # 19.1.1: limitado pela capacidade orçamentária; 7 dias de soldo (D-18b)
        blocked = debt.discretionary_refusal(Level.UNION, 0)
        if blocked is not None:
            return blocked
        needed, cash = cost * params.VACANCY_PAY_DAYS, ledger.available_of(ledger.union_account().pk) - debt.due_soon(Level.UNION, 0, params.VACANCY_PAY_DAYS, now)
        if needed > cash:
            return refuse("BUDGET_CAPACITY_EXCEEDED", daily_payroll_cents=cost, days=params.VACANCY_PAY_DAYS, required=needed, union_cash_cents=cash)
    return None


def set_vacancies(player_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        _lock_players([player_id])
        list(Barracks.objects.select_for_update().order_by("pk"))
        refusal = vacancies_refusal(player_id, target)
        if refusal is not None:
            return refusal
        Barracks.objects.filter(pk=target["barracks"]).update(vacancies=target["quantity"])
        return ActionResult(True, "OK", {"barracks": target["barracks"], "vacancies": target["quantity"]})


def _incompatible(player_id: int) -> Optional[ActionResult]:
    """19.1: militar não tem outro emprego, não é dono de empresa e não ocupa cargo político."""
    if soldier_of(player_id) is not None:
        return refuse("ALREADY_ENLISTED")
    if jobs.current_job(player_id) is not None or school_staff.job_of(player_id) is not None:
        return refuse("HAS_JOB")
    if Position.objects.filter(holder_id=player_id, kind=PositionKind.OWNER.value).exclude(company__status=CompanyStatus.ARCHIVED.value).exists():
        return refuse("OWNS_COMPANY")
    if politics.mandate_of(player_id) is not None:
        return refuse("HOLDS_POLITICAL_OFFICE")
    return None


def enlist_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not _params(target, "barracks") or not _is_id(target["barracks"]):
        return refuse("INVALID_PARAMS")
    row = Barracks.objects.filter(pk=target["barracks"]).first()
    if row is None:
        return refuse("BARRACKS_NOT_FOUND", barracks=target["barracks"])
    return _incompatible(player_id) or (None if row.vacancies > 0 else refuse("NO_VACANCY", barracks=row.pk))


def enlist(player_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        _lock_players([player_id])
        if _params(target, "barracks") and _is_id(target["barracks"]):
            Barracks.objects.select_for_update().filter(pk=target["barracks"]).first()
        refusal = enlist_refusal(player_id, target)
        if refusal is not None:
            return refusal
        row = Barracks.objects.get(pk=target["barracks"])
        row.vacancies -= 1
        row.save(update_fields=["vacancies"])
        s = Soldier.objects.create(player_id=player_id, barracks=row, enlisted_at=game_clock.now())
        return ActionResult(True, "OK", {"soldier": s.pk, "barracks": row.pk, "city": row.city_id, "daily_pay_cents": pay_of(Rank.SOLDIER)})


def leave_refusal(player_id: Any) -> Optional[ActionResult]:
    if soldier_of(player_id) is None:
        return refuse("NOT_A_SOLDIER")
    return refuse("IN_OPERATION") if committed(player_id) else None                  # mobilizado, não abandona o posto no meio da ação


def leave_army(player_id: Any) -> ActionResult:
    with transaction.atomic():
        _lock_players([player_id])
        refusal = leave_refusal(player_id)
        if refusal is not None:
            return refusal
        discharge(player_id, DischargeReason.LEFT, game_clock.now())
        return ActionResult(True, "OK", {})


def discharge(player_id: int, reason: DischargeReason, at: int) -> bool:
    """Encerra o serviço; o posto de comando fica vago. A Especialização Militar é do jogador e permanece (19.38). O jogador já deve estar travado."""
    _leave_operation(player_id, SideName.ARMY, at)
    return bool(Soldier.objects.filter(player_id=player_id, ended_at__isnull=True).update(ended_at=at, end_reason=reason.value))


def _leave_operation(player_id: int, side: SideName, at: int) -> None:
    Participant.objects.filter(player_id=player_id, side=side.value, status=ParticipantStatus.ACTIVE.value).update(status=ParticipantStatus.LEFT.value, ended_at=at)


# --- Exército: cadeia de comando (19.2) ------------------------------------------------------------------------------------------------------------------

def appoint_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    """Presidente → Marechal; Marechal → Generais; General → Capitães do seu Estado. Só militares; um titular por território; o posto precisa estar vago."""
    if not _params(target, "player", "rank") or not _is_id(target["player"]) or target["rank"] not in (Rank.MARSHAL.value, Rank.GENERAL.value, Rank.CAPTAIN.value):
        return refuse("INVALID_PARAMS")
    rank, soldier = Rank(target["rank"]), soldier_of(target["player"])
    mine = soldier_of(actor_id)
    if rank is Rank.MARSHAL and politics.holder(Office.PRESIDENT) != actor_id:
        return refuse("NOT_PRESIDENT")
    if rank is Rank.GENERAL and (mine is None or mine.rank != Rank.MARSHAL.value):
        return refuse("NOT_MARSHAL")
    if rank is Rank.CAPTAIN and (mine is None or mine.rank != Rank.GENERAL.value):
        return refuse("NOT_GENERAL")
    if soldier is None:
        return refuse("NOT_A_SOLDIER", player=target["player"])
    if rank is Rank.CAPTAIN and soldier.barracks.city.state_id != mine.barracks.city.state_id:
        return refuse("OUTSIDE_COMMAND", player=target["player"])
    order = list(Rank)
    if order.index(rank) <= order.index(Rank(soldier.rank)):
        return refuse("NOT_A_PROMOTION", rank=soldier.rank)
    territory = {Rank.MARSHAL: 0, Rank.GENERAL: soldier.barracks.city.state_id, Rank.CAPTAIN: soldier.barracks.city_id}[rank]
    holder = commander(rank, territory)
    if holder is not None:
        return refuse("POST_TAKEN", rank=rank.value, holder=holder.player_id)
    return None


def appoint(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        ids = [actor_id] + ([target["player"]] if isinstance(target, dict) and _is_id(target.get("player")) else [])
        _lock_players(ids)
        list(Barracks.objects.select_for_update().order_by("pk"))            # serializa a disputa pelo mesmo posto
        refusal = appoint_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        s, now = soldier_of(target["player"]), game_clock.now()
        RankChange.objects.create(soldier=s, old=s.rank, new=target["rank"], by=actor_id, at=now)
        Soldier.objects.filter(pk=s.pk).update(rank=target["rank"])
        return ActionResult(True, "OK", {"player": s.player_id, "rank": target["rank"], "daily_pay_cents": pay_of(Rank(target["rank"]))})


# --- soldo (19.1; 11 §11.1.0) --------------------------------------------------------------------------------------------------------------------------------

def pay_soldiers(at: int) -> Dict[str, Any]:
    """Um dia de soldo na virada do dia, pago pela União. O excedente dos limites é descartado; a falta de caixa vira obrigação da União. Idempotente por (serviço, dia)."""
    payroll.ensure_limits_provider()
    day, keys = competence_day_of(at), []
    for s in Soldier.objects.filter(ended_at__isnull=True, enlisted_at__lt=at).order_by("id"):
        due = pay_of(Rank(s.rank))
        if due <= 0:
            continue
        key = f"military_pay:{s.pk}:{day}"
        done = remuneration.submit_remuneration(key=key, player_id=s.player_id, payer_id=ledger.union_account().pk, nature=Nature.MILITARY_PAY, due=due, earned_at=at,
                                                policy=Policy.PENDING, reference_kind="soldier", reference_id=f"{s.pk}:{day}", tax_rate=legal.income_tax_rate(), competence_day=day)
        if not done.ok:
            raise RuntimeError(f"soldo do militar {s.pk}: {done.code} {done.detail}")
        keys.append(key)
    if not keys:
        return {"day": day, "count": 0}
    paid = remuneration.liquidate_remuneration(batch=f"military_pay:{day}", at=at, keys=keys)
    if not paid.ok:
        raise RuntimeError(f"folha militar do dia {day}: {paid.code} {paid.detail}")
    return {"day": day, "count": paid.detail["count"]}


# --- Milícia: leitura ---------------------------------------------------------------------------------------------------------------------------------------

@memo
def membership_of(player_id: int) -> Optional[Membership]:
    return first(_membership(player_id))


def member_count(militia_id: int) -> int:
    return Membership.objects.filter(militia_id=militia_id, ended_at__isnull=True).count()


def bank_of(militia_id: int):
    return ledger.get_or_create_account(AccountKind.MILITIA_BANK, militia_id)


def public_view(militia_id: int, viewer_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """Página pública (19.7.4): a milícia anônima não mostra a composição, só o número de membros. Quem é membro vê os colegas."""
    m = Militia.objects.filter(pk=militia_id).first()
    if m is None:
        return None
    members = list(Membership.objects.filter(militia=m, ended_at__isnull=True).order_by("joined_at", "pk").values_list("player_id", flat=True))
    hidden = m.anonymous and viewer_id not in members
    return {"id": m.pk, "name": m.name, "members": len(members), "dormant": m.leader_id is None, "anonymous": m.anonymous, "composition_hidden": hidden,
            "member_ids": None if hidden else members, "leader": None if hidden else m.leader_id}


# --- Milícia: fundação e membros ---------------------------------------------------------------------------------------------------------------------------------

def _name_ok(name: Any) -> bool:
    return isinstance(name, str) and 3 <= len(name.strip()) <= 80 and name.isprintable()


def found_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not _params(target, "name") or not _name_ok(target["name"]):
        return refuse("INVALID_PARAMS")
    if membership_of(player_id) is not None:
        return refuse("ALREADY_IN_A_MILITIA")
    if Militia.objects.filter(name=target["name"].strip()).exists():
        return refuse("NAME_TAKEN")
    if ledger.available_of(ledger.player_account(player_id).pk) < params.MILITIA_FOUNDING_COST_CENTS:
        return refuse("INSUFFICIENT_FUNDS", cost_cents=params.MILITIA_FOUNDING_COST_CENTS)
    return None


def found_militia(player_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        _lock_players([player_id])
        refusal = found_refusal(player_id, target)
        if refusal is not None:
            return refusal
        m = _create(player_id, target["name"].strip(), LeaderChange.FOUNDED)
        cost = params.MILITIA_FOUNDING_COST_CENTS
        if cost:
            paid = ledger.transfer(ledger.player_account(player_id).pk, ledger.sink_account().pk, cost, Nature.MILITIA_FOUNDING, key=f"militia_founding:{m.pk}",
                                   reference_kind="militia", reference_id=m.pk)
            if not paid.ok:
                raise RuntimeError(f"fundação da milícia: {paid.code} {paid.detail}")
        return ActionResult(True, "OK", {"militia": m.pk, "cost_cents": cost})


def _create(player_id: int, name: str, how: LeaderChange, scenario: str = "") -> Militia:
    now = game_clock.now()
    m = Militia.objects.create(name=name, founder_id=player_id, leader_id=player_id, founded_at=now, scenario=scenario)
    Membership.objects.create(militia=m, player_id=player_id, joined_at=now)
    LeadershipEvent.objects.create(militia=m, kind=how.value, new=player_id, at=now)
    bank_of(m.pk)
    return m


def request_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not _params(target, "militia") or not _is_id(target["militia"]):
        return refuse("INVALID_PARAMS")
    m = Militia.objects.filter(pk=target["militia"]).first()
    if m is None:
        return refuse("MILITIA_NOT_FOUND")
    if m.leader_id is None:
        return refuse("MILITIA_DORMANT")
    if membership_of(player_id) is not None:
        return refuse("ALREADY_IN_A_MILITIA")
    if JoinRequest.objects.filter(militia=m, player_id=player_id, status=RequestStatus.PENDING.value).exists():
        return refuse("ALREADY_REQUESTED")
    return None


def request_join(player_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        _lock_players([player_id])
        refusal = request_refusal(player_id, target)
        if refusal is not None:
            return refusal
        r = JoinRequest.objects.create(militia_id=target["militia"], player_id=player_id, created_at=game_clock.now())
        return ActionResult(True, "OK", {"request": r.pk})


@prepared
def _led(player_id):
    return Militia.objects.filter(leader_id=player_id)[:1]


def _led_by(player_id: int) -> Optional[Militia]:
    return first(_led(player_id))


def decide_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not _params(target, "request", "approve") or not _is_id(target["request"]) or not isinstance(target["approve"], bool):
        return refuse("INVALID_PARAMS")
    r = JoinRequest.objects.filter(pk=target["request"], status=RequestStatus.PENDING.value).first()
    m = _led_by(player_id)
    if r is None or m is None or r.militia_id != m.pk:
        return refuse("REQUEST_NOT_FOUND" if m is not None else "NOT_LEADER")
    if target["approve"] and membership_of(r.player_id) is not None:
        return refuse("ALREADY_IN_A_MILITIA")
    if target["approve"] and member_count(m.pk) >= member_cap(m):
        return refuse("MILITIA_FULL", cap=member_cap(m))
    return None


def decide_request(player_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        r = JoinRequest.objects.filter(pk=target.get("request") if isinstance(target, dict) and _is_id(target.get("request")) else None).first()
        _lock_players([player_id] + ([r.player_id] if r else []))
        if r is not None:
            Militia.objects.select_for_update().filter(pk=r.militia_id).first()
        refusal = decide_refusal(player_id, target)
        if refusal is not None:
            return refusal
        now = game_clock.now()
        status = RequestStatus.APPROVED if target["approve"] else RequestStatus.REJECTED
        JoinRequest.objects.filter(pk=r.pk).update(status=status.value, decided_at=now)
        if target["approve"]:
            Membership.objects.create(militia_id=r.militia_id, player_id=r.player_id, joined_at=now)
            JoinRequest.objects.filter(player_id=r.player_id, status=RequestStatus.PENDING.value).update(status=RequestStatus.WITHDRAWN.value, decided_at=now)
        return ActionResult(True, "OK", {"player": r.player_id, "status": status.value})


def leave_militia_refusal(player_id: Any) -> Optional[ActionResult]:
    return None if membership_of(player_id) is not None else refuse("NOT_A_MEMBER")


def _leave(membership: Membership, reason: MembershipEnd, now: int) -> None:
    """Sai da organização; se era o líder, a liderança passa pela mesma sucessão da deposição (19.37). A milícia deve estar travada."""
    Membership.objects.filter(pk=membership.pk).update(ended_at=now, end_reason=reason.value)
    _leave_operation(membership.player_id, SideName.MILITIA, now)
    m = Militia.objects.get(pk=membership.militia_id)
    if m.successor_id == membership.player_id:
        Militia.objects.filter(pk=m.pk).update(successor=None)
        m.successor_id = None
    if m.leader_id == membership.player_id:
        succeed(m, now)


def succeed(m: Militia, now: int) -> Optional[int]:
    """19.37: sucessor designado ainda membro → membro mais antigo ainda vinculado (empate: menor id de vínculo) → dormente."""
    others = Membership.objects.filter(militia=m, ended_at__isnull=True).exclude(player_id=m.leader_id)
    chosen, kind = None, LeaderChange.DORMANT
    if m.successor_id is not None and others.filter(player_id=m.successor_id).exists():
        chosen, kind = m.successor_id, LeaderChange.SUCCESSOR
    else:
        oldest = others.order_by("joined_at", "pk").first()
        if oldest is not None:
            chosen, kind = oldest.player_id, LeaderChange.OLDEST_MEMBER
    LeadershipEvent.objects.create(militia=m, kind=kind.value, old=m.leader_id, new=chosen, at=now)
    Militia.objects.filter(pk=m.pk).update(leader=chosen, successor=None)
    return chosen


def leave_militia(player_id: Any) -> ActionResult:
    with transaction.atomic():
        _lock_players([player_id])
        refusal = leave_militia_refusal(player_id)
        if refusal is not None:
            return refusal
        mine = membership_of(player_id)
        Militia.objects.select_for_update().get(pk=mine.militia_id)
        _leave(mine, MembershipEnd.LEFT, game_clock.now())
        return ActionResult(True, "OK", {"militia": mine.militia_id})


def lead_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    """Atos do líder sobre um membro (19.7.2): `remove`, `successor` (designar) ou `transfer` (passar a liderança)."""
    if not _params(target, "player", "act") or not _is_id(target["player"]) or target["act"] not in ("remove", "successor", "transfer"):
        return refuse("INVALID_PARAMS")
    m = _led_by(player_id)
    if m is None:
        return refuse("NOT_LEADER")
    if target["player"] == player_id:
        return refuse("SAME_PLAYER")
    other = membership_of(target["player"])
    if other is None or other.militia_id != m.pk:
        return refuse("NOT_A_MEMBER", player=target["player"])
    if target["act"] == "successor" and m.successor_id == target["player"]:
        return refuse("ALREADY_SUCCESSOR")
    return None


def lead(player_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        _lock_players([player_id] + ([target["player"]] if isinstance(target, dict) and _is_id(target.get("player")) else []))
        led = _led_by(player_id)
        if led is not None:
            Militia.objects.select_for_update().get(pk=led.pk)
        refusal = lead_refusal(player_id, target)
        if refusal is not None:
            return refusal
        now, m, other = game_clock.now(), _led_by(player_id), target["player"]
        if target["act"] == "remove":
            _leave(membership_of(other), MembershipEnd.REMOVED, now)
        elif target["act"] == "successor":
            Militia.objects.filter(pk=m.pk).update(successor=other)
        else:
            LeadershipEvent.objects.create(militia=m, kind=LeaderChange.TRANSFERRED.value, old=player_id, new=other, at=now)
            Militia.objects.filter(pk=m.pk).update(leader=other, successor=None)
        return ActionResult(True, "OK", {"militia": m.pk, "act": target["act"], "player": other})


def anonymity_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not _params(target, "anonymous") or not isinstance(target["anonymous"], bool):
        return refuse("INVALID_PARAMS")
    m = _led_by(player_id)
    if m is None:
        return refuse("NOT_LEADER")
    return refuse("NO_CHANGE") if m.anonymous == target["anonymous"] else None


def set_anonymity(player_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        _lock_players([player_id])
        refusal = anonymity_refusal(player_id, target)
        if refusal is not None:
            return refusal
        Militia.objects.filter(leader_id=player_id).update(anonymous=target["anonymous"])
        return ActionResult(True, "OK", {"anonymous": target["anonymous"]})


def donate_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not _params(target, "militia", "amount_cents") or not _is_id(target["militia"]) or not _is_id(target["amount_cents"]):
        return refuse("INVALID_PARAMS")
    if not Militia.objects.filter(pk=target["militia"]).exists():
        return refuse("MILITIA_NOT_FOUND")
    if ledger.available_of(ledger.player_account(player_id).pk) < target["amount_cents"]:
        return refuse("INSUFFICIENT_FUNDS")
    return None


def donate(player_id: Any, target: Any) -> ActionResult:
    """19.9: qualquer jogador doa ao banco da milícia; é transferência de dinheiro existente."""
    with transaction.atomic():
        _lock_players([player_id])
        refusal = donate_refusal(player_id, target)
        if refusal is not None:
            return refusal
        n = _donations(player_id) + 1
        paid = ledger.transfer(ledger.player_account(player_id).pk, bank_of(target["militia"]).pk, target["amount_cents"], Nature.DONATION, key=f"militia_donation:{player_id}:{n}",
                               reference_kind="militia", reference_id=target["militia"])
        return paid if not paid.ok else ActionResult(True, "OK", {"militia": target["militia"], "amount_cents": target["amount_cents"]})


def _donations(player_id: int) -> int:
    from ledger.models import Entry
    return Entry.objects.filter(from_account_id=ledger.player_account(player_id).pk, nature=Nature.DONATION.value, reference_kind="militia").count()


# --- cenário e deposição -----------------------------------------------------------------------------------------------------------------------------------------

def seed_barracks(city_id: int, *, scenario: str, soldiers: Iterable[int] = (), vacancies: int = 0) -> ActionResult:
    """Quartel inicial do cenário (19.3, 19.46), num lote vago do Governo, com militares que são contas reais."""
    if not scenario:
        return refuse("SCENARIO_REQUIRED")
    if not City.objects.filter(pk=city_id).exists():
        return refuse("CITY_NOT_FOUND")
    with transaction.atomic():
        soldiers = sorted(set(soldiers))
        _lock_players(soldiers)
        lot = (Lot.objects.select_for_update(of=("self",))          # só o lote: o PostgreSQL recusa travar o lado opcional do join
               .filter(neighborhood__city_id=city_id, occupation="empty", barracks__isnull=True, government_seats__isnull=True, title__isnull=True, category__in=("institutional", "special"))
               .order_by("category", "pk").first())
        if lot is None:
            return refuse("NO_FREE_LOT", city=city_id)
        for p in soldiers:
            problem = _incompatible(p)
            if problem is not None:
                return problem
        row = Barracks.objects.create(lot=lot, city_id=city_id, scenario=scenario, vacancies=vacancies, created_at=game_clock.now())
        for p in soldiers:
            Soldier.objects.create(player_id=p, barracks=row, enlisted_at=game_clock.now())
        return ActionResult(True, "OK", {"barracks": row.pk, "soldiers": len(soldiers)})


def seed_militia(leader_id: int, name: str, *, scenario: str, members: Iterable[int] = ()) -> ActionResult:
    """Milícia inicial do cenário (19.46). A dotação do banco, se houver, é linha do cenário monetário (`militia_bank`, 24 §24.11)."""
    if not scenario:
        return refuse("SCENARIO_REQUIRED")
    if not _name_ok(name):
        return refuse("INVALID_PARAMS")
    people = sorted({leader_id, *members})
    with transaction.atomic():
        _lock_players(people)
        if Membership.objects.filter(player_id__in=people, ended_at__isnull=True).exists():
            return refuse("ALREADY_IN_A_MILITIA")
        if Militia.objects.filter(name=name.strip()).exists():
            return refuse("NAME_TAKEN")
        m = _create(leader_id, name.strip(), LeaderChange.SCENARIO, scenario)
        fits = [level for level, cap in params.FACILITY[Facility.HQ].items() if cap >= len(people)]
        if not fits:
            transaction.set_rollback(True)
            return refuse("MILITIA_FULL", cap=max(params.FACILITY[Facility.HQ].values()))
        Militia.objects.filter(pk=m.pk).update(hq=min(fits))                                  # a Sede da organização que já existia comporta os membros que ela tem
        for p in people:
            if p != leader_id:
                Membership.objects.create(militia=m, player_id=p, joined_at=m.founded_at)
        return ActionResult(True, "OK", {"militia": m.pk, "members": len(people)})


def take_power(militia_id: int, event_id: Any, at: int):
    """
    19.35-19.37: o líder da milícia vencedora assume a Presidência e a liderança da milícia passa adiante (a organização não é dissolvida). Quem chama é a resolução das
    ações na sede do governo (D-07/D-08); aqui está só a consequência, que já tem regra completa.
    """
    with transaction.atomic():
        m = Militia.objects.get(pk=militia_id)
        if m.leader_id is None:
            raise ValueError("milícia dormente não vence ação")
        _lock_players([m.leader_id])
        m = Militia.objects.select_for_update().get(pk=militia_id)
        leader = m.leader_id
        mandate = politics_services.depose_president(leader, event_id, at)
        _leave(Membership.objects.get(player_id=leader, ended_at__isnull=True), MembershipEnd.LEFT, at)
        return mandate


# --- integração ------------------------------------------------------------------------------------------------------------------------------------------------------

def _hire_guard(player_id: int) -> Optional[ActionResult]:
    return None if soldier_of(player_id) is None else refuse("IS_A_SOLDIER", player=player_id)


def _founder_check(player_id: int, now: int) -> Optional[ActionResult]:
    return None if soldier_of(player_id) is None else refuse("IS_A_SOLDIER", player=player_id)


def _on_office_taken(player_id: int, at: int) -> None:
    discharge(player_id, DischargeReason.POLITICAL_OFFICE, at)


def organization_rows() -> List[Dict[str, Any]]:
    """14 §14.3.9: maior organização por número de membros vinculados; o anonimato não esconde a contagem."""
    return list(Militia.objects.annotate(n=Count("memberships", filter=Q(memberships__ended_at__isnull=True))).filter(n__gt=0).order_by("-n", "pk").values("pk", "name", "n"))


def register() -> None:
    jobs.register_hire_guard(PROVIDER, _hire_guard)
    finance.register_founder_check(PROVIDER, _founder_check)
    politics_services.register_office_taken_hook(PROVIDER, _on_office_taken)
    ticks.register(ticks.WORLD, TickKind.DAILY, PAY_TICK, priority=45)(lambda tick, ctx: pay_soldiers(tick.at))       # entre a folha política (40) e a das empresas (50)
    from . import operations
    operations.register()
