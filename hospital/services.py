"""
Alimentação hospitalar de subsistência (D-20, GD 2026-12-24; financiamento e abastecimento: mandato do GD de 2026-12-27, parte 3).

Quem é internado por desnutrição recebe alimentação de subsistência: nada entra no inventário, não há bônus para o paciente, a recuperação basta para voltar às atividades e as penalidades da
internação continuam. O nível não é um número escolhido: é a menor Nutrição com que a alta acontece fora da Saúde Crítica (`subsistence_level`), pelas próprias regras do 04.

DE ONDE VEM  o estoque do hospital do Município; faltando, compra de emergência numa oferta aberta do Varejo, com estoque, atendimento e imposto reais.
QUEM PAGA    o Município. O paciente devolve a parte que o Prefeito fixou (0% a 50% do custo), só até onde o dinheiro dele alcança: nunca fica devendo.
             Se o caixa do Município não alcança a compra de emergência, paga o Estado; se nem o Estado, a União. O que foi adiantado vira dívida do MUNICÍPIO com quem pagou (`hospital_advance`).
             Se ninguém alcança, a pessoa não é servida e o motivo fica registrado. Nenhum dinheiro nasce aqui.
"""
from __future__ import annotations

from dataclasses import replace
from decimal import ROUND_CEILING, Decimal
from typing import Any, Dict, List, Optional

from django.db import transaction

from budget.constants import Area, Level
from budget.govs import account_of
from catalog import services as catalog
from core import clock as game_clock
from core import experimental, ticks
from core.breakdown import Calc, Explained
from core.timeline import SECONDS_PER_TEN_MINUTES, TickKind
from geography.models import City
from ledger import obligations, services as ledger
from ledger.constants import Nature
from ledger.models import Account
from market import offers, search
from players import rules, hooks, qol, services as players
from players.balance import Balance, get_balance
from players.models import Player
from players.services import ActionResult
from procurement import services as procurement
from procurement.constants import PublicStockOperation
from travel.models import PlayerLocation

from . import policy
from .models import FED, NOT_NEEDED, UNSERVED, WAITING, HospitalStay

TICK_NAME = "hospital.feeding_round"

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

def _city_of(player_id: int) -> Optional[int]:
    return PlayerLocation.objects.filter(player_id=player_id).values_list("lot__neighborhood__city_id", flat=True).first()


def on_access(player: Player, now: int) -> None:
    if not player.is_hospitalized(now):
        return
    bal = get_balance()
    if HospitalStay.objects.filter(player=player, until=player.hospitalized_until).exists():
        return
    hungry = _undernourished(player.nutrition, bal)
    HospitalStay.objects.get_or_create(player=player, until=player.hospitalized_until, defaults={
        "city_id": _city_of(player.pk), "admitted_at": player.hospitalized_until - bal.hospitalization_duration_seconds if player.hospitalized_since is None else player.hospitalized_since, "malnutrition": hungry, "nutrition_at_admission": player.nutrition,
        "feeding": WAITING if hungry else NOT_NEEDED})


def admit(player_id: int, admitted_at: int, until: int) -> None:
    """Internação vinda de outro sistema (04 §14; 19 §19.32), com a duração que ele deu. O jogador já está travado e com `hospitalized_until` gravado."""
    player, bal = Player.objects.get(pk=player_id), get_balance()
    hungry = _undernourished(player.nutrition, bal)
    HospitalStay.objects.get_or_create(player=player, until=until, defaults={"city_id": _city_of(player_id), "admitted_at": admitted_at, "malnutrition": hungry, "nutrition_at_admission": player.nutrition,
                                                                            "feeding": WAITING if hungry else NOT_NEEDED})


# --- ronda alimentar --------------------------------------------------------------------------------------------------------------------

def _payers(stay: HospitalStay) -> List[Any]:
    """Contas na ordem em que respondem: Município, Estado, União (3.2)."""
    state = City.objects.values_list("state_id", flat=True).get(pk=stay.city_id)
    return [account_of(Level.MUNICIPALITY, stay.city_id), account_of(Level.STATE, state), account_of(Level.UNION, 0)]


def _from_stock(stay: HospitalStay, need: Decimal, now: int) -> Optional[Dict[str, Any]]:
    """Serve do estoque: o alimento que cobre a necessidade com o menor custo."""
    options = []
    for row in policy.food_stock(stay.city_id):
        units = int((need / catalog.food_of(row.product.key).nutrition_amount).to_integral_value(rounding=ROUND_CEILING))
        if units <= row.quantity:
            options.append((row.value_cents * units // row.quantity, row.product.key, units, row.account_id))
    if not options:
        return None
    _, key, units, account = min(options)
    movement = f"hospital:{stay.pk}:meal"
    moved = procurement.move_stock(account, key, -units, PublicStockOperation.MEAL, key=movement, reference_kind="hospital_stay", reference_id=stay.pk, at=now)
    return {"payer": account, "product": key, "units": units, "cost": moved.detail["value_cents"], "stock_key": movement, "ledger_key": "", "advance": False} if moved.ok else None


def _from_market(stay: HospitalStay, need: Decimal) -> Any:
    """Compra de emergência. Devolve o que comprou ou a recusa (texto) de quem chegou mais perto."""
    why = "NO_FOOD_FOR_SALE" if _best_food(None, need) is None else "NO_FOOD_WITHIN_BUDGET"
    if why == "NO_FOOD_FOR_SALE":
        return why
    for i, payer in enumerate(_payers(stay)):
        choice = _best_food(ledger.available_of(payer.pk), need)
        if choice is None:
            continue
        _, offer, units = choice
        bought = offers.buy_for_government(payer.pk, offer["offer"], units, destination=f"hospital:{stay.pk}")
        if bought.ok:
            return {"payer": payer.pk, "product": offer["product"], "units": units, "cost": bought.detail["total_cents"], "stock_key": "", "ledger_key": bought.detail["ledger_key"], "advance": i > 0}
        why = bought.code
    return why


# O mandato (3.3) manda comprar no Varejo. Com TODAS as lojas fechadas, isso deixou países inteiros internados para sempre ao lado de fábricas cheias de pão (ensaios de 2026-12-28): esta chave
# mede a alternativa. No jogo normal ela está desligada; ligar é decisão do GD (R-11).
WHOLESALE_PARAM = "hospital.emergency_wholesale"
experimental.declare(WHOLESALE_PARAM, bool, "sem nenhuma loja vendendo comida, a compra de emergência do hospital aceita ofertas da Indústria", "mandato de 2026-12-27, 3.3; DECISOES_PENDENTES R-11")


def _best_food(budget: Optional[int], need: Decimal):
    """A oferta com o menor custo para cobrir a necessidade, entre as que o orçamento alcança (None = qualquer uma): (custo, oferta, unidades)."""
    for audience in ("player", *(("company",) if experimental.value(WHOLESALE_PARAM) else ())):
        best = None
        on_sale = search.Query(purpose="food", audience=audience, sells_now=audience == "player")
        for cheapest in search.cheapest_per_product(on_sale, 50):
            gain = catalog.food_of(cheapest["product"]).nutrition_amount
            if not gain:
                continue
            units = int((need / gain).to_integral_value(rounding=ROUND_CEILING))
            row = _enough(cheapest, units, on_sale)
            if row is None:
                continue
            cost = units * row["unit_price_cents"]
            if (budget is None or cost <= budget) and (best is None or (cost, row["offer"]) < (best[0], best[1]["offer"])):
                best = (cost, row, units)
        if best is not None:
            return best
    return None


def _enough(cheapest: Dict[str, Any], units: int, on_sale: "search.Query") -> Optional[Dict[str, Any]]:
    """A mais barata do produto que vende a refeição INTEIRA. O anúncio mais barato pode ter sobrado com uma unidade, e isso não quer dizer que falte comida nos outros."""
    if min(cheapest["remaining"], cheapest["sells_now"]) >= units:
        return cheapest
    rows = search.search(replace(on_sale, purpose=None, product=cheapest["product"], min_quantity=units))["offers"]
    return next((r for r in rows if r["sells_now"] >= units), None)


def _fail(stay: HospitalStay, code: str, **detail) -> ActionResult:
    HospitalStay.objects.filter(pk=stay.pk).update(reason=code)
    return ActionResult(False, code, {"stay": stay.pk, **detail})


def feed(stay_id: int) -> ActionResult:
    """Serve UMA internação à espera. Ordem de travas: jogador → empresa → oferta → contas."""
    with transaction.atomic():
        stay = HospitalStay.objects.get(pk=stay_id)
        with players.locked_player(stay.player_id) as (player, now, bal):
            stay.refresh_from_db()
            if stay.feeding != WAITING:
                return ActionResult(True, "OK", {"already": stay.feeding})
            if player.hospitalized_until != stay.until or now >= stay.until:
                HospitalStay.objects.filter(pk=stay.pk).update(feeding=UNSERVED, reason=stay.reason or "DISCHARGED")
                return ActionResult(False, "DISCHARGED", {"stay": stay.pk})
            if stay.city_id is None:                                                               # internação registrada antes de a cidade ser guardada
                stay.city_id = _city_of(player.pk)
                stay.save(update_fields=["city"])
            level = subsistence_level(player.health, stay.until - now, bal)
            need = level.value - player.nutrition
            if need <= 0:
                HospitalStay.objects.filter(pk=stay.pk).update(feeding=NOT_NEEDED)
                return ActionResult(True, "OK", {"stay": stay.pk, "units": 0})
            treasury, patient = account_of(Level.MUNICIPALITY, stay.city_id), ledger.player_account(player.pk)
            list(Account.objects.select_for_update().filter(pk=treasury.pk))                       # a mesma ordem da entrega de um contrato: conta, depois estoque
            meal = _from_stock(stay, need, now) or _from_market(stay, need)
            if isinstance(meal, str):
                return _fail(stay, meal)
            rule, cost = policy.policy_of(stay.city_id), meal["cost"]
            share = min(cost * rule["copay_percent"] // 100, ledger.available_of(patient.pk))      # cobra o que há; nunca cria dívida
            if share:
                paid = ledger.transfer(patient.pk, meal["payer"], share, Nature.TREATMENT, key=f"hospital:{stay.pk}:share", reference_kind="hospital_stay", reference_id=stay.pk, at=now, category=Area.HEALTH.value)
                share = share if paid.ok else 0
            if meal["advance"] and cost > share:
                owed = obligations.open_obligation(treasury.pk, meal["payer"], cost - share, Nature.REIMBURSEMENT, key=f"hospital:{stay.pk}:advance", reference_kind=policy.ADVANCE, reference_id=stay.pk, at=now)
                if not owed.ok:
                    raise RuntimeError(f"adiantamento da internação {stay.pk}: {owed.code} {owed.detail}")
            before = player.nutrition
            players.apply_food_locked(player, need, None, now)                                     # subsistência: o que passa do nível é desperdício, nunca vantagem
            HospitalStay.objects.filter(pk=stay.pk).update(
                feeding=FED, reason="", fed_at=now, product=catalog.get_product(meal["product"]), units=meal["units"], cost_cents=cost, patient_paid_cents=share, payer_account_id=meal["payer"],
                ledger_key=meal["ledger_key"], stock_key=meal["stock_key"],
                explained={"level": level.to_dict(), "nutrition_before": str(before), "nutrition_after": str(player.nutrition), "product": meal["product"], "copay_percent": rule["copay_percent"], "advance": meal["advance"]})
            return ActionResult(True, "OK", {"stay": stay.pk, "units": meal["units"], "cost": cost, "patient_paid": share, "nutrition": player.nutrition, "source": "stock" if meal["stock_key"] else "market", "advance": meal["advance"]})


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
    qol.register_qol_base_provider("public_health", policy.qol_bonus)
    from legislation import campaigns
    rules.register_stay_reduction("health_campaign", lambda player, at: campaigns.stay_reduction(_city_of(player.pk), at) if campaigns.Campaign.objects.exists() else None)
    ticks.register(ticks.WORLD, TickKind.DAILY, "hospital.city_health", priority=96)(lambda tick, ctx: policy.refresh(tick.at))
    ticks.register(ticks.WORLD, TickKind.HOURLY, TICK_NAME, priority=60)(lambda tick, ctx: feeding_round(tick.at))
