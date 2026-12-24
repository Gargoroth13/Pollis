"""
Alimentação hospitalar de subsistência (D-20, decisão do GD de 2026-12-24).

Aprovado: quem é internado por desnutrição recebe alimentação de subsistência; nada entra no inventário; não há bônus de QoL; a recuperação basta para voltar às
atividades; as penalidades da internação continuam; o custo é real, sem recurso infinito nem gasto sem registro.

NÃO definido (P-02): QUEM paga e de onde vem a comida. Enquanto isso, o parâmetro experimental `hospital.feeding` é None e a internação é só registrada, com o motivo
`FINANCING_UNDEFINED`. Num ensaio ele diz o pagador e a parte cobrada do paciente; a comida é COMPRADA de uma oferta aberta de Varejo, com estoque e capacidade de venda reais.

O nível de subsistência não é um número escolhido: é o menor valor de Nutrição com que o paciente chega à alta fora da Saúde Crítica (`subsistence_level`), pelas próprias regras do 04.
"""
from __future__ import annotations

from decimal import ROUND_CEILING, Decimal
from typing import Any, Dict, List, Optional

from django.db import transaction

from budget.constants import Level
from budget.govs import account_of
from catalog import services as catalog
from core import clock as game_clock
from core import experimental, ticks
from core.breakdown import Calc, Explained
from core.timeline import SECONDS_PER_TEN_MINUTES, TickKind
from ledger import services as ledger
from ledger.constants import Nature
from market import offers, search
from players import hooks, services as players
from players.balance import Balance, get_balance
from players.models import Player
from players.services import ActionResult
from travel.models import PlayerLocation

from .models import FED, NOT_NEEDED, UNSERVED, WAITING, HospitalStay

TICK_NAME = "hospital.feeding_round"
PARAM = "hospital.feeding"
PAYERS = {"municipality": Level.MUNICIPALITY, "state": Level.STATE, "union": Level.UNION}


def _parse(value: Any) -> Dict[str, Any]:
    v = experimental.table(value)
    if set(v) != {"payer", "patient_share"} or v["payer"] not in PAYERS or not 0 <= Decimal(str(v["patient_share"])) <= 1:
        raise ValueError("hospital.feeding = {payer: municipality|state|union, patient_share: 0..1}")
    return {"payer": v["payer"], "patient_share": Decimal(str(v["patient_share"]))}


experimental.declare(PARAM, _parse, "quem paga a alimentação hospitalar e quanto cabe ao paciente", "04, complemento D-20; pendência P-02")


def _undernourished(nutrition: Decimal, bal: Balance) -> bool:
    """A penalidade de Nutrição, sozinha, supera a recuperação de base: é ela que impede a Saúde de subir."""
    return bal.health_nutrition_penalty_max * (1 - nutrition / bal.nutrition_max) > bal.health_base_recovery_per_cycle


def _health_after(level: Decimal, health: Decimal, cycles: int, bal: Balance) -> Decimal:
    n = level
    for _ in range(cycles):
        health = max(Decimal(0), min(bal.health_max, health + bal.health_base_recovery_per_cycle - bal.health_nutrition_penalty_max * (1 - n / bal.nutrition_max)))
        n = max(Decimal(0), n - bal.nutrition_decay_per_cycle)
    return health


def subsistence_level(health: Decimal, seconds_left: int, bal: Balance) -> Explained:
    """Menor Nutrição inteira com que a alta acontece fora da Saúde Crítica (04 §12). Nem a Nutrição cheia bastando, é o máximo."""
    cycles = max(0, seconds_left // SECONDS_PER_TEN_MINUTES)
    low, high = 0, int(bal.nutrition_max)
    while low < high:
        mid = (low + high) // 2
        if _health_after(Decimal(mid), health, cycles, bal) > bal.health_critical_exit:
            high = mid
        else:
            low = mid + 1
    return Calc("subsistence_level", low).cap("nutrition_max", bal.nutrition_max).result()


# --- registro da internação (hook de acesso: só escreve a própria linha) ---------------------------------------------------------------

def on_access(player: Player, now: int) -> None:
    if not player.is_hospitalized(now):
        return
    bal = get_balance()
    hungry = _undernourished(player.nutrition, bal)
    HospitalStay.objects.get_or_create(player=player, until=player.hospitalized_until, defaults={
        "admitted_at": player.hospitalized_until - bal.hospitalization_duration_seconds, "malnutrition": hungry, "nutrition_at_admission": player.nutrition,
        "feeding": WAITING if hungry else NOT_NEEDED})


# --- ronda alimentar --------------------------------------------------------------------------------------------------------------------

def _payer(player_id: int, rule: Dict[str, Any]):
    city = PlayerLocation.objects.select_related("lot__neighborhood__city").get(player_id=player_id).lot.neighborhood.city
    level = PAYERS[rule["payer"]]
    return account_of(level, {Level.UNION: 0, Level.STATE: city.state_id, Level.MUNICIPALITY: city.pk}[level])


def _best_food(budget: int, need: Decimal):
    """A oferta com o menor custo para cobrir a necessidade, entre as que o orçamento alcança: (custo, oferta, unidades)."""
    best = None
    for row in search.cheapest_per_product(search.Query(purpose="food", audience="player", sells_now=True), 50):
        gain = catalog.food_of(row["product"]).nutrition_amount
        if not gain:
            continue
        units = int((need / gain).to_integral_value(rounding=ROUND_CEILING))
        cost = units * row["unit_price_cents"]
        if units <= row["remaining"] and cost <= budget and (best is None or (cost, row["offer"]) < (best[0], best[1]["offer"])):
            best = (cost, row, units)
    return best


def _fail(stay: HospitalStay, code: str, **detail) -> ActionResult:
    HospitalStay.objects.filter(pk=stay.pk).update(reason=code)
    return ActionResult(False, code, {"stay": stay.pk, **detail})


def feed(stay_id: int) -> ActionResult:
    """Serve UMA internação à espera. Ordem de travas: jogador → empresa → oferta → contas."""
    rule = experimental.value(PARAM)
    with transaction.atomic():
        stay = HospitalStay.objects.get(pk=stay_id)
        with players.locked_player(stay.player_id) as (player, now, bal):
            stay.refresh_from_db()
            if stay.feeding != WAITING:
                return ActionResult(True, "OK", {"already": stay.feeding})
            if player.hospitalized_until != stay.until or now >= stay.until:
                HospitalStay.objects.filter(pk=stay.pk).update(feeding=UNSERVED, reason=stay.reason or "DISCHARGED")
                return ActionResult(False, "DISCHARGED", {"stay": stay.pk})
            if rule is None:
                return _fail(stay, "FINANCING_UNDEFINED")
            level = subsistence_level(player.health, stay.until - now, bal)
            need = level.value - player.nutrition
            if need <= 0:
                HospitalStay.objects.filter(pk=stay.pk).update(feeding=NOT_NEEDED)
                return ActionResult(True, "OK", {"stay": stay.pk, "units": 0})
            payer, patient = _payer(player.pk, rule), ledger.player_account(player.pk)
            choice = _best_food(ledger.available_of(payer.pk), need)
            if choice is None:
                return _fail(stay, "NO_FOOD_WITHIN_BUDGET", available=ledger.available_of(payer.pk))
            _, offer, units = choice
            bought = offers.buy_for_government(payer.pk, offer["offer"], units, destination=f"hospital:{stay.pk}")
            if not bought.ok:
                return _fail(stay, bought.code)
            cost = bought.detail["total_cents"]
            share = min(int(cost * rule["patient_share"]), ledger.available_of(patient.pk))         # cobra o que há; nunca cria dívida
            if share:
                paid = ledger.transfer(patient.pk, payer.pk, share, Nature.TREATMENT, key=f"hospital:{stay.pk}:share", reference_kind="hospital_stay", reference_id=stay.pk, at=now)
                share = share if paid.ok else 0
            before = player.nutrition
            players.apply_food_locked(player, need, None, now)                                     # subsistência: o que passa do nível é desperdício, nunca vantagem
            HospitalStay.objects.filter(pk=stay.pk).update(
                feeding=FED, reason="", fed_at=now, product=catalog.get_product(offer["product"]), units=units, cost_cents=cost, patient_paid_cents=share, payer_account=payer, ledger_key=bought.detail["ledger_key"],
                explained={"level": level.to_dict(), "nutrition_before": str(before), "nutrition_after": str(player.nutrition), "product": offer["product"], "rule": {k: str(v) for k, v in rule.items()}})
            return ActionResult(True, "OK", {"stay": stay.pk, "units": units, "cost": cost, "patient_paid": share, "nutrition": player.nutrition})


def feeding_round(at: int) -> List[int]:
    """Cada internação à espera, em ordem de chegada. Uma que falhe não impede as outras."""
    served = []
    for pk in list(HospitalStay.objects.filter(feeding=WAITING).order_by("id").values_list("pk", flat=True)):
        if feed(pk).ok:
            served.append(pk)
    return served


def view(player_id: int, limit: int = 10) -> List[Dict[str, Any]]:
    return list(HospitalStay.objects.filter(player_id=player_id).order_by("-id")[:limit].values(
        "admitted_at", "until", "malnutrition", "feeding", "reason", "units", "cost_cents", "patient_paid_cents"))


def register() -> None:
    hooks.register_access_hook("hospital.stays", on_access)
    ticks.register(ticks.WORLD, TickKind.HOURLY, TICK_NAME, priority=60)(lambda tick, ctx: feeding_round(tick.at))
