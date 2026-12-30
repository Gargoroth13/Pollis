"""
Ações, mobilização e resolução (design/19 §19.12-19.39; números de `19a`, provisórios por mandato do GD de 2026-12-27).

  DECLARAR     o líder escolhe cidade e tipo (pacífica ou violenta); na capital nacional pode mirar a Sede do Governo. Objetivo e prazo congelados pela arrecadação de 30 dias da cidade. O Exército sabe na hora.
  ARRECADAÇÃO  o imposto atribuído à cidade entra direto na retenção enquanto a ação dura (`ledger.register_tax_resolver`); por isso há no máximo uma ação por cidade. Vitória: banco da milícia. Senão: União.
  PARTICIPAR   cada membro decide. Compromete-se, pega 1 arma, 1 armadura e 1 kit se houver (só na violenta) e parte. Militares: o comando mobiliza e o transporte é automático, por conta da União.
  PRESENÇA     só conta quem está no lugar na hora da conta. Quem está comprometido não trabalha, não estuda, não treina e não produz; pode viajar, e fora de lá não conta.
  VIRADA       uma vez por dia: a violenta compara poderes, move o Controle e hospitaliza; a pacífica move a Supressão. Ninguém morre e a Saúde não cai (19.32).
  FIM          vitória, repressão, prazo, desistência, abandono ou renúncia do Presidente (19.36). Todo equipamento comprometido está perdido (19.29). Na Sede do Governo a vitória depõe o governo (19.35).

COMANDO  Capitão: militares da cidade dele. General: do Estado, se o Capitão pediu ou o posto está vago. Marechal: do país, se o General pediu ou o posto está vago.
Travas: jogadores em ordem → ação → milícia → contas e estoque.
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional

from django.db import transaction
from django.db.models import Q, Sum

from core import clock as game_clock, ticks
from core.breakdown import Explained
from core.prepared import first, prepared
from core.readscope import steady
from core.timeline import TickKind
from geography.models import City
from geography.services import national_capital
from ledger import services as ledger
from ledger.constants import TAX_NATURES
from ledger.models import Entry
from ledger.money import competence_day_of
from players.models import Player
from players.qol import qol_base_effective
from players.services import ActionResult
from politics import rules as politics, seats
from politics.constants import EndReason, Office
from politics.models import Mandate
from procurement import services as public_stock
from procurement.constants import PublicStockOperation
from skills.constants import Skill
from skills.models import PlayerSkill, Specialization
from travel import services as travel
from travel.models import Journey, PlayerLocation

from . import formulas, params, services as s, supply
from .constants import WON, Facility, OperationKind, OperationStatus, ParticipantStatus, Rank, SideName
from .models import ArmyState, Militia, Operation, OperationDay, Participant, Reinforcement, Soldier

refuse = s.refuse
D = Decimal
RESOLVER, MODIFIER, BLOCK, TICK = "militia_operations", "military_mobilization", "military_operations", "military_operations"


# --- leitura ------------------------------------------------------------------------------------------------------------------------------

@prepared
def _active():
    return Operation.objects.filter(status=OperationStatus.ACTIVE.value).order_by("pk")


@steady
def active() -> Dict[int, Operation]:
    """{cidade: ação em curso}. Quase sempre vazio."""
    return {o.city_id: o for o in _active()}


@prepared
def _participation(player_id):
    return Participant.objects.select_related("operation").filter(player_id=player_id, status=ParticipantStatus.ACTIVE.value)[:1]


def participation_of(player_id: int) -> Optional[Participant]:
    return first(_participation(player_id)) if active() else None            # sem ação em curso ninguém está comprometido


def city_revenue(city_id: int, at: int) -> int:
    """19.15-19.16: impostos atribuídos à cidade nos últimos 30 dias."""
    day = competence_day_of(at)
    return Entry.objects.filter(nature__in=[n.value for n in TAX_NATURES], explained__territory=f"city:{city_id}", competence_day__gt=day - params.REVENUE_WINDOW_DAYS, competence_day__lte=day).aggregate(t=Sum("amount"))["t"] or 0


def present(op: Operation, side: Optional[SideName] = None) -> List[Participant]:
    """Comprometidos que estão no lugar agora (quem está a caminho ainda tem a localização de origem)."""
    rows = (Participant.objects.filter(operation=op, status=ParticipantStatus.ACTIVE.value, player_id__in=PlayerLocation.objects.filter(lot_id=op.lot_id).values("player_id"))
            .exclude(player_id__in=Journey.objects.filter(completed=False).values("player_id")))
    return list((rows if side is None else rows.filter(side=side.value)).order_by("pk"))


# --- declarar (19.15) ---------------------------------------------------------------------------------------------------------------------------

def _lot_for(city_id: int, seat: bool) -> Optional[int]:
    return seats.seat_of(Office.PRESIDENT, 0) if seat else seats.seat_of(Office.MAYOR, city_id)


def declare_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not s._params(target, "city", "kind", "seat") or not s._is_id(target["city"]) or target["kind"] not in {k.value for k in OperationKind} or not isinstance(target["seat"], bool):
        return refuse("INVALID_PARAMS")
    m = s._led_by(player_id)
    if m is None:
        return refuse("NOT_LEADER")
    if not City.objects.filter(pk=target["city"]).exists():
        return refuse("CITY_NOT_FOUND", city=target["city"])
    capital = national_capital()
    if target["seat"] and capital != target["city"]:
        return refuse("NOT_THE_CAPITAL", city=target["city"])
    now = game_clock.now() if now is None else now
    if m.resting_until is not None and m.resting_until > now:
        return refuse("MILITIA_RESTING", until=m.resting_until)
    if Operation.objects.filter(militia=m, status=OperationStatus.ACTIVE.value).exists():
        return refuse("ALREADY_IN_OPERATION")
    if target["city"] in active():
        return refuse("CITY_UNDER_OPERATION", city=target["city"])
    return None if _lot_for(target["city"], target["seat"]) is not None else refuse("NO_SEAT_IN_CITY", city=target["city"])


def declare(player_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        s._lock_players([player_id])
        list(City.objects.select_for_update().filter(pk=target["city"]) if isinstance(target, dict) and s._is_id(target.get("city")) else ())          # serializa a disputa pela mesma cidade
        refusal = declare_refusal(player_id, target)
        if refusal is not None:
            return refusal
        now, m = game_clock.now(), Militia.objects.select_for_update().get(leader_id=player_id)
        revenue = city_revenue(target["city"], now)
        days = formulas.duration_days(revenue)
        goal = formulas.target_points(days, target["seat"])
        n = Operation.objects.count() + 1
        box = ledger.open_retention("region_revenue", f"operation:{m.pk}:{n}:{now}")
        president = politics.holder(Office.PRESIDENT)
        op = Operation.objects.create(militia=m, leader_id=player_id, kind=target["kind"], city_id=target["city"], seat=target["seat"], lot_id=_lot_for(target["city"], target["seat"]), declared_at=now, days=days,
                                      revenue_cents=revenue, target=goal.value, suppression=params.SUPPRESSION_START if target["kind"] == OperationKind.PEACEFUL.value else 0, retention=box,
                                      president_mandate=None if president is None else politics.mandate_of(president).pk)
        from history import news
        news.conflict_started(op.pk, m.name, place_of(op), now)
        return ActionResult(True, "OK", {"operation": op.pk, "days": days, "target": goal, "revenue_cents": revenue, "lot": op.lot_id})


def place_of(op: Operation) -> str:
    return "a Sede do Governo" if op.seat else City.objects.values_list("name", flat=True).get(pk=op.city_id)


# --- participar (19.12) ------------------------------------------------------------------------------------------------------------------------------

def _operation(target: Any, *keys: str) -> Any:
    if not s._params(target, "operation", *keys) or not s._is_id(target["operation"]):
        return refuse("INVALID_PARAMS")
    op = Operation.objects.filter(pk=target["operation"], status=OperationStatus.ACTIVE.value).first()
    return op if op is not None else refuse("OPERATION_NOT_ACTIVE")


def join_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    op = _operation(target)
    if isinstance(op, ActionResult):
        return op
    mine = s.membership_of(player_id)
    if mine is None or mine.militia_id != op.militia_id:
        return refuse("NOT_A_MEMBER")
    now = game_clock.now() if now is None else now
    if participation_of(player_id) is not None or Participant.objects.filter(operation=op, player_id=player_id).exists():
        return refuse("ALREADY_IN_OPERATION")
    if Player.objects.filter(pk=player_id, hospitalized_until__gt=now).exists():
        return refuse("HOSPITALIZED")
    return _trip_refusal(player_id, op)


def _trip_refusal(player_id: int, op: Operation) -> Optional[ActionResult]:
    """Quem já viaja para outro lugar, ou não tem como pagar a ida, não se compromete: a resposta vem antes da tentativa."""
    journey = Journey.objects.filter(player_id=player_id, completed=False).first()
    if journey is not None:
        return refuse("ALREADY_TRAVELING", arrives_at=journey.arrives_at)
    here = PlayerLocation.objects.select_related("lot").get(player_id=player_id).lot
    if here.pk == op.lot_id:
        return None
    player = Player.objects.get(pk=player_id)
    return travel.funds_refusal(player, travel.quote_travel(here, op.lot, player=player).amount)


def _equip(op: Operation, account_id: int, side: SideName, key: str, now: int) -> Dict[str, bool]:
    """19.21: um de cada, do que houver. Sai do estoque agora e não volta."""
    if op.kind != OperationKind.VIOLENT.value:
        return {}
    kit = params.MILITIA_KIT if side is SideName.MILITIA else params.ARMY_KIT
    return {slot: public_stock.stock_of(account_id, product) > 0 and public_stock.move_stock(account_id, product, -1, PublicStockOperation.MOBILIZED, key=f"{key}:{slot}", reference_kind="operation",
                                                                                          reference_id=op.pk, at=now).ok for slot, product in kit.items()}


def _enter(op: Operation, player_id: int, side: SideName, account_id: int, now: int) -> ActionResult:
    p = Participant.objects.create(operation=op, player_id=player_id, side=side.value, joined_at=now)
    Participant.objects.filter(pk=p.pk).update(**_equip(op, account_id, side, f"operation:{op.pk}:{player_id}", now))
    trip = travel.start_travel(player_id, op.lot_id)                                         # quem já está lá não viaja
    if trip.ok:
        return ActionResult(True, "OK", {"arrives_at": trip.detail["arrives_at"]})
    return ActionResult(True, "OK", {"arrives_at": now}) if trip.code == "SAME_LOCATION" else trip


def join(player_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        s._lock_players([player_id])
        if isinstance(target, dict) and s._is_id(target.get("operation")):
            Operation.objects.select_for_update().filter(pk=target["operation"]).first()
        refusal = join_refusal(player_id, target)
        if refusal is not None:
            return refusal
        op, now = Operation.objects.get(pk=target["operation"]), game_clock.now()
        done = _enter(op, player_id, SideName.MILITIA, s.bank_of(op.militia_id).pk, now)
        if not done.ok:                                                                       # em viagem para outro lugar, ou sem dinheiro para ir: nada aconteceu
            transaction.set_rollback(True)
            return done
        p = Participant.objects.get(operation=op, player_id=player_id)
        return ActionResult(True, "OK", {"operation": op.pk, **done.detail, "weapon": p.weapon, "armor": p.armor, "kit": p.kit})


def quit_refusal(player_id: Any) -> Optional[ActionResult]:
    p = participation_of(player_id)
    if p is None:
        return refuse("NOT_IN_OPERATION")
    return refuse("UNDER_ORDERS") if p.side == SideName.ARMY.value else None                    # o militar sai do Exército, não da ação


def quit_operation(player_id: Any) -> ActionResult:
    with transaction.atomic():
        s._lock_players([player_id])
        refusal = quit_refusal(player_id)
        if refusal is not None:
            return refusal
        p = participation_of(player_id)
        Participant.objects.filter(pk=p.pk).update(status=ParticipantStatus.LEFT.value, ended_at=game_clock.now())
        return ActionResult(True, "OK", {"operation": p.operation_id})


def withdraw_refusal(player_id: Any) -> Optional[ActionResult]:
    m = s._led_by(player_id)
    if m is None:
        return refuse("NOT_LEADER")
    return None if Operation.objects.filter(militia=m, status=OperationStatus.ACTIVE.value).exists() else refuse("OPERATION_NOT_ACTIVE")


def withdraw(player_id: Any) -> ActionResult:
    with transaction.atomic():
        s._lock_players([player_id])
        refusal = withdraw_refusal(player_id)
        if refusal is not None:
            return refusal
        op = Operation.objects.select_for_update().get(militia__leader_id=player_id, status=OperationStatus.ACTIVE.value)
        _finish(op, OperationStatus.WITHDRAWN, game_clock.now())
        return ActionResult(True, "OK", {"operation": op.pk})


# --- resposta do Exército (19.13-19.14) ------------------------------------------------------------------------------------------------------------------

def _authority(soldier: Optional[Soldier], op: Operation) -> Optional[Dict[str, Any]]:
    """O filtro de quartéis que este oficial pode mobilizar para esta ação; None = não é com ele."""
    if soldier is None:
        return None
    city = op.city
    asked = set(Reinforcement.objects.filter(operation=op).values_list("to_rank", flat=True))
    if soldier.rank == Rank.CAPTAIN.value and soldier.barracks.city_id == city.pk:
        return {"barracks__city_id": city.pk}
    if soldier.rank == Rank.GENERAL.value and soldier.barracks.city.state_id == city.state_id and (Rank.GENERAL.value in asked or s.commander(Rank.CAPTAIN, city.pk) is None):
        return {"barracks__city__state_id": city.state_id}
    if soldier.rank == Rank.MARSHAL.value and (Rank.MARSHAL.value in asked or s.commander(Rank.GENERAL, city.state_id) is None):
        return {}
    return None


def available(op: Operation, officer: Soldier, now: int) -> List[int]:
    """Militares em prontidão ao alcance deste comando, do mais forte ao mais fraco (Físico; depois o mais antigo)."""
    scope = _authority(officer, op)
    if scope is None:
        return []
    rows = (Soldier.objects.filter(ended_at__isnull=True, enlisted_at__lte=now - params.MIN_SERVICE_SECONDS, player__health__gte=params.MIN_HEALTH, **scope)
            .exclude(player__hospitalized_until__gt=now).exclude(player_id__in=Participant.objects.filter(Q(status=ParticipantStatus.ACTIVE.value) | Q(operation=op)).values("player_id"))
            .exclude(player_id__in=Journey.objects.filter(completed=False).values("player_id")))
    ids = list(rows.order_by("pk").values_list("player_id", flat=True))
    level = dict(PlayerSkill.objects.filter(player_id__in=ids, skill=Skill.PHYSICAL.value).values_list("player_id", "level"))
    return sorted(ids, key=lambda i: -level.get(i, D(0)))


def mobilize_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    op = _operation(target, "quantity")
    if isinstance(op, ActionResult):
        return op
    if not s._is_id(target["quantity"]) or target["quantity"] > 10_000:
        return refuse("INVALID_PARAMS")
    mine = s.soldier_of(player_id)
    if _authority(mine, op) is None:
        return refuse("OUTSIDE_COMMAND")
    ready = len(available(op, mine, game_clock.now() if now is None else now))
    return None if ready >= target["quantity"] else refuse("NOT_ENOUGH_SOLDIERS", ready=ready, requested=target["quantity"])


def mobilize(player_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        op = _operation(target, "quantity")
        ids = [] if isinstance(op, ActionResult) or s.soldier_of(player_id) is None or not s._is_id(target["quantity"]) else available(op, s.soldier_of(player_id), game_clock.now())[:target["quantity"]]
        s._lock_players([player_id, *ids])
        if not isinstance(op, ActionResult):
            Operation.objects.select_for_update().filter(pk=op.pk).first()
        refusal = mobilize_refusal(player_id, target)
        if refusal is not None:
            return refusal
        now, account = game_clock.now(), ledger.union_account().pk
        chosen = available(op, s.soldier_of(player_id), now)[:target["quantity"]]
        if set(chosen) - set(ids):                                                                 # outro comando levou alguém entre a leitura e a trava: tente de novo
            return refuse("CONCURRENT_CHANGE")
        sent = []
        for soldier in chosen:
            done = _enter(op, soldier, SideName.ARMY, account, now)
            if not done.ok:
                raise RuntimeError(f"mobilização do militar {soldier}: {done.code} {done.detail}")
            sent.append(soldier)
        return ActionResult(True, "OK", {"operation": op.pk, "mobilized": len(sent)})


_ASKS = {Rank.CAPTAIN.value: Rank.GENERAL, Rank.GENERAL.value: Rank.MARSHAL}


def reinforce_refusal(player_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    op = _operation(target)
    if isinstance(op, ActionResult):
        return op
    mine = s.soldier_of(player_id)
    if mine is None or mine.rank not in _ASKS or _authority(mine, op) is None:
        return refuse("OUTSIDE_COMMAND")
    return refuse("ALREADY_REQUESTED") if Reinforcement.objects.filter(operation=op, to_rank=_ASKS[mine.rank].value).exists() else None


def reinforce(player_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        s._lock_players([player_id])
        if isinstance(target, dict) and s._is_id(target.get("operation")):
            Operation.objects.select_for_update().filter(pk=target["operation"]).first()
        refusal = reinforce_refusal(player_id, target)
        if refusal is not None:
            return refusal
        rank = _ASKS[s.soldier_of(player_id).rank]
        Reinforcement.objects.create(operation_id=target["operation"], to_rank=rank.value, by_id=player_id, at=game_clock.now())
        return ActionResult(True, "OK", {"operation": target["operation"], "to": rank.value})


# --- a virada do dia (19.23) ----------------------------------------------------------------------------------------------------------------------------------

def army_state() -> ArmyState:
    return ArmyState.objects.get_or_create(pk=1)[0]


def measure_national_qol(at: int) -> Optional[Decimal]:
    """19.42: média da QoL Base efetiva dos jogadores ativos (última ação há menos de 72 h). Sem ninguém ativo, vale a última medida."""
    from players.balance import get_balance
    from rankings.models import ActivityStreak
    from rankings.params import STREAK_MAX_GAP_SECONDS
    bal, values = get_balance(), []
    for player in Player.objects.filter(pk__in=ActivityStreak.objects.filter(last_action_at__gt=at - STREAK_MAX_GAP_SECONDS).values("player_id")).iterator():
        values.append(qol_base_effective(player, at, bal).value)
    state = army_state()
    if values:
        state.national_qol, state.qol_at = (sum(values, D(0)) / len(values)).quantize(D("0.000001")), at
        state.save(update_fields=["national_qol", "qol_at"])
    return state.national_qol


def _side(rows: List[Participant]) -> formulas.Side:
    ids = [p.player_id for p in rows]
    physical = dict(PlayerSkill.objects.filter(player_id__in=ids, skill=Skill.PHYSICAL.value).values_list("player_id", "level"))
    spec = dict(Specialization.objects.filter(player_id__in=ids, key=params.SPECIALIZATION_KEY).values_list("player_id", "value"))
    return formulas.Side([physical.get(i, D(0)) for i in ids], [spec.get(i, D(0)) for i in ids], sum(p.weapon for p in rows), sum(p.armor for p in rows))


def _wound(op: Operation, rows: List[Participant], against: Decimal, day: int, rng, at: int) -> Dict[str, Any]:
    kits = [p for p in rows if p.kit and p.kit_used_on is None]
    out: Dict[str, Any] = formulas.casualties(len(rows), against, len(kits), rng)
    for p in kits[:out["treated"]]:
        Participant.objects.filter(pk=p.pk).update(kit_used_on=day)
    hurt = sorted(rng.sample([p.player_id for p in rows], out["wounded"]))
    chosen = hurt[out["treated"]:]
    seconds = formulas.hospital_seconds(against)
    _hospitalize(chosen, at + seconds, at)
    Participant.objects.filter(operation=op, player_id__in=chosen).update(status=ParticipantStatus.WOUNDED.value, ended_at=at)
    return {**out, "hours": seconds // 3600, "players": chosen}


def _hospitalize(player_ids: Iterable[int], until: int, at: int) -> None:
    """Estado compartilhado do 04 §14, com a duração do combate. Não muda a Saúde. Os jogadores já estão travados."""
    for p in Player.objects.filter(pk__in=list(player_ids)):
        if p.hospitalized_until is not None and p.hospitalized_until >= until:
            continue
        Player.objects.filter(pk=p.pk).update(hospitalized_until=until, hospitalized_since=at)
        from hospital import services as hospital
        hospital.admit(p.pk, at, until)


def resolve_day(op_id: int, at: int) -> Optional[OperationDay]:
    """A conta de um dia de uma ação. Idempotente por dia de competência."""
    with transaction.atomic():
        ids = list(Participant.objects.filter(operation_id=op_id, status=ParticipantStatus.ACTIVE.value).values_list("player_id", flat=True))
        leader = Militia.objects.filter(operations=op_id).values_list("leader_id", flat=True).first()
        president = politics.holder(Office.PRESIDENT) if Operation.objects.filter(pk=op_id, seat=True).exists() else None          # a vitória na sede mexe também com ele
        s._lock_players([*ids, *(p for p in (leader, president) if p)])
        op = Operation.objects.select_for_update().select_related("militia", "city").get(pk=op_id)
        day = competence_day_of(at) - competence_day_of(op.declared_at)
        if op.status != OperationStatus.ACTIVE.value or day < 1 or OperationDay.objects.filter(operation=op, day=day).exists():
            return None
        if _president_resigned(op):
            _finish(op, OperationStatus.SETTLED, at)
            return None
        for p in ids:
            _arrive(p, at)
        here = present(op)
        militia, army = [p for p in here if p.side == SideName.MILITIA.value], [p for p in here if p.side == SideName.ARMY.value]
        seed = f"operation:{op.pk}:{day}:{at}"
        rng = formulas.dice(seed)
        row = (_violent if op.kind == OperationKind.VIOLENT.value else _peaceful)(op, day, at, militia, army, rng, seed)
        op.refresh_from_db()
        committed = Participant.objects.filter(operation=op, side=SideName.MILITIA.value, status=ParticipantStatus.ACTIVE.value).exists()
        if op.kind == OperationKind.VIOLENT.value and op.control >= op.target or op.kind == OperationKind.PEACEFUL.value and op.suppression <= 0:
            _finish(op, OperationStatus.DECISIVE if day <= op.days * params.DECISIVE_SHARE else OperationStatus.VICTORY, at)
        elif op.kind == OperationKind.PEACEFUL.value and op.suppression >= params.SUPPRESSION_LIMIT:
            _finish(op, OperationStatus.REPRESSED, at)
        elif not committed:
            _finish(op, OperationStatus.ABANDONED, at)
        elif day >= op.days:
            _finish(op, OperationStatus.DEFEAT, at)
        return row


def _arrive(player_id: int, at: int) -> None:
    journey = Journey.objects.filter(player_id=player_id, completed=False, arrives_at__lte=at).first()
    if journey is not None:
        travel.complete_journey(journey)


def _violent(op: Operation, day: int, at: int, militia: List[Participant], army: List[Participant], rng, seed: str) -> OperationDay:
    state, qol = army_state(), measure_national_qol(at)
    ours, theirs = formulas.operational_power(_side(militia), qol=qol), formulas.operational_power(_side(army), readiness=state.readiness)
    result = formulas.advantage(ours.value, theirs.value, rng)
    a = result["advantage"]
    before = op.control
    after = max(D(0), before + params.CONTROL_PER_DAY * a)
    hurt = {"militia": _wound(op, militia, -a, day, rng, at) if militia and army else {}, "army": _wound(op, army, a, day, rng, at) if militia and army else {}}
    Operation.objects.filter(pk=op.pk).update(control=after)
    return OperationDay.objects.create(operation=op, day=day, at=at, militia=len(militia), army=len(army), advantage=a, before=before, after=after, detail={
        "seed": seed, "luck": str(result["luck"]), "militia_power": ours.to_dict(), "army_power": theirs.to_dict(), "wounded": hurt, "target": str(op.target)})


def _peaceful(op: Operation, day: int, at: int, militia: List[Participant], army: List[Participant], rng, seed: str) -> OperationDay:
    step = formulas.suppression_step(len(militia), len(army)) if militia else (params.SUPPRESSION_PER_DAY if army else D(0))
    before = op.suppression
    after = min(params.SUPPRESSION_LIMIT, max(D(0), before + step))
    Operation.objects.filter(pk=op.pk).update(suppression=after)
    return OperationDay.objects.create(operation=op, day=day, at=at, militia=len(militia), army=len(army), advantage=(-step / params.SUPPRESSION_PER_DAY).quantize(D("0.000001")), before=before, after=after, detail={
        "seed": seed, "step": str(step), "soldier_weight": params.SOLDIER_SUPPRESSION})


def _president_resigned(op: Operation) -> bool:
    """19.36: a renúncia encerra a disputa pela Sede do Governo, sem vencedor militar."""
    return op.seat and op.president_mandate is not None and Mandate.objects.filter(pk=op.president_mandate, end_reason=EndReason.RESIGNED.value).exists()


# --- o fim (19.28-19.37) -------------------------------------------------------------------------------------------------------------------------------------------

def _finish(op: Operation, status: OperationStatus, at: int) -> None:
    """Encerra com a ação travada: destino da arrecadação, descanso, feridos da derrota, deposição e notícia."""
    op.retention.refresh_from_db()
    kept, won = op.retention.balance, status.value in WON
    Operation.objects.filter(pk=op.pk).update(status=status.value, ended_at=at, retained_cents=kept)
    if kept:
        destination = s.bank_of(op.militia_id).pk if won else ledger.union_account().pk
        paid = ledger.release_retention(op.retention_id, destination, key=f"operation:{op.pk}:release", reference_kind="operation", reference_id=op.pk, at=at)
        if not paid.ok:
            raise RuntimeError(f"arrecadação retida da ação {op.pk}: {paid.code}")
    if status is OperationStatus.DEFEAT and op.kind == OperationKind.VIOLENT.value and op.target > 0:                     # 19.31: a severidade é o quanto faltou para o objetivo
        hours = int(params.HOSPITAL_HOURS[0] * (1 - min(D(1), op.control / op.target)))
        if hours:
            _hospitalize([p.player_id for p in present(op, SideName.MILITIA)], at + hours * 3600, at)
    Participant.objects.filter(operation=op, status=ParticipantStatus.ACTIVE.value).update(status=ParticipantStatus.FINISHED.value, ended_at=at)
    Militia.objects.filter(pk=op.militia_id).update(resting_until=at + params.COOLDOWN_SECONDS)
    from history import news
    news.conflict_result(op.pk, op.militia.name, place_of(op), won, at)
    if won and op.seat and Militia.objects.filter(pk=op.militia_id, leader__isnull=False).exists():
        s.take_power(op.militia_id, f"operation:{op.pk}", at)


def register() -> None:
    from players import hooks
    ledger.register_tax_resolver(RESOLVER, tax_resolver)
    travel.register_travel_modifier(MODIFIER, travel_modifier)
    hooks.register_block_provider(BLOCK, block_provider)
    ticks.register(ticks.WORLD, TickKind.DAILY, TICK, priority=46)(lambda tick, ctx: advance(tick.at))                              # depois do soldo (45)
    ticks.register(ticks.WORLD, TickKind.HOURLY, "militia_requisitions", priority=61)(lambda tick, ctx: supply.advance_requisitions(tick.at))


def advance(at: int) -> Dict[str, Any]:
    """Uma vez por dia, na virada: resolve cada ação e ajusta a prontidão institucional (19.4)."""
    fought = 0
    for op_id in list(Operation.objects.filter(status=OperationStatus.ACTIVE.value).order_by("pk").values_list("pk", flat=True)):
        row = resolve_day(op_id, at)
        fought += int(row is not None and row.army > 0)
    _readiness(competence_day_of(at), fought > 0, at)
    return {"operations_resolved": fought}


def _readiness(day: int, engaged: bool, at: int) -> None:
    with transaction.atomic():
        army_state()
        state = ArmyState.objects.select_for_update().get(pk=1)
        if state.readiness_day is not None and state.readiness_day >= day:
            return
        change = -params.READINESS_LOSS_PER_DAY if engaged else D(0) if state.readiness >= 1 else params.READINESS_RECOVERY_PER_DAY * formulas.training_efficiency(supply.investment_per_soldier(at)).value
        state.readiness, state.readiness_day = min(D(1), max(params.READINESS_FLOOR, state.readiness + change)).quantize(D("0.0001")), day
        state.save(update_fields=["readiness", "readiness_day"])


# --- integração ----------------------------------------------------------------------------------------------------------------------------------------------------

def tax_resolver(territory, at: int) -> Optional[int]:
    """19.16: o imposto atribuído a uma cidade sob ação vai para a retenção dela."""
    if territory is None or territory[0] != "city":
        return None
    op = active().get(territory[1])
    return None if op is None else op.retention_id


def travel_modifier(player, origin, destination) -> Optional[travel.TravelModifier]:
    """19.8 (Logística) para a milícia a caminho da ação; transporte do militar por conta da União (19.13)."""
    if player is None or not active():
        return None
    p = participation_of(player.pk)
    if p is None or p.operation.lot_id != destination.pk:
        return None
    if p.side == SideName.ARMY.value:
        return travel.TravelModifier("army_transport", cost_factor=D(0))
    percent = supply.capacity_of(Militia.objects.get(pk=p.operation.militia_id), Facility.LOGISTICS)
    return travel.TravelModifier("militia_logistics", time_factor=1 - D(percent) / 100) if percent else None


def block_provider(player, action, now, activity) -> Optional[str]:
    return "IN_OPERATION" if action.value in ("work", "study") and s.committed(player.pk) else None


# --- telas ------------------------------------------------------------------------------------------------------------------------------------------------------------

def view(op: Operation, viewer_id: Optional[int] = None) -> Dict[str, Any]:
    """Página pública da ação (19.44). Os nomes da milícia anônima não aparecem para quem é de fora; o Controle, os dias e os números, sim."""
    counts = Counter(Participant.objects.filter(operation=op).values_list("side", "status"))
    here = Counter(p.side for p in present(op)) if op.status == OperationStatus.ACTIVE.value else Counter()
    return {"operation": op.pk, "militia": op.militia.name, "kind": op.kind, "city": op.city.name, "seat": op.seat, "status": op.status, "declared_at": op.declared_at, "days": op.days, "target": op.target,
            "control": op.control, "suppression": op.suppression, "revenue_cents": op.revenue_cents, "retained_cents": op.retained_cents if op.retained_cents is not None else op.retention.balance,
            "ended_at": op.ended_at, "committed": {side.value: counts[(side.value, ParticipantStatus.ACTIVE.value)] for side in SideName}, "present": {side.value: here[side.value] for side in SideName},
            "history": [{"day": h.day, "militia": h.militia, "army": h.army, "advantage": h.advantage, "before": h.before, "after": h.after, "detail": h.detail} for h in op.history.order_by("day")]}


