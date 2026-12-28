"""
Decisões do Prefeito sobre a comida do hospital, indicadores públicos e o benefício de QoL (mandato do GD de 2026-12-27, 3.1, 3.3 e 3.4).

  set_hospital_policy   {"city", "copay_percent": 0–50, "reserve_days": n}       a reserva desejada precisa caber na capacidade física
  buy_hospital_food     {"city", "offer", "quantity"}                            compra EMERGENCIAL no Varejo, para o estoque

O estoque do hospital é o estoque público do Município (`procurement`): entra por contrato de fornecimento, compra emergencial ou dotação de cenário; sai por refeição servida. Cada unidade guarda o
que custou. A reserva desejada é uma META que a página compara com a cobertura; ninguém compra sozinho em nome do Prefeito.

QoL dos MORADORES: `máximo × participação × atendimento`, recalculado uma vez por dia sobre os 7 dias anteriores. Participação = o que o Município pagou de fato (sem a parte do paciente e sem o que o
Estado ou a União adiantou) ÷ o custo total. Atendimento = servidos ÷ (servidos + não servidos). Sem ninguém atendido não há benefício: promessa não conta. Com adiantamento ainda não devolvido, zero.
"""
from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Any, Dict, List, Optional

from django.db import transaction
from django.db.models import Count, Q, Sum

from budget import plans
from budget.authority import authority_refusal
from budget.constants import Area, Level
from budget.govs import account_of
from catalog.models import FoodProfile
from core import clock as game_clock
from core.breakdown import Calc, Explained
from core.prepared import first, prepared
from core.readscope import steady_once
from geography.models import City
from ledger import services as ledger
from ledger.constants import ObligationStatus
from ledger.models import Account, Obligation
from market import offers
from market.models import Offer
from players.models import Player
from players.services import ActionResult
from procurement import services as procurement
from procurement.constants import PublicStockOperation
from procurement.models import PublicStock

from . import params
from .models import FED, UNSERVED, WAITING, CityHealth, HospitalPolicy, HospitalStay

DAY = 86_400
ADVANCE = "hospital_advance"              # referência da obrigação do Município com quem adiantou o atendimento
POLICY_KEYS, BUY_KEYS = frozenset({"city", "copay_percent", "reserve_days"}), frozenset({"city", "offer", "quantity"})


def refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


def _pos(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 < v < 2 ** 63


# --- decisão em vigor ------------------------------------------------------------------------------------------------------------------

def policy_of(city: int) -> Dict[str, Any]:
    row = HospitalPolicy.objects.filter(city_id=city).order_by("-pk").first()
    return {"copay_percent": params.DEFAULT_COPAY_PERCENT if row is None else row.copay_percent, "reserve_days": params.DEFAULT_RESERVE_DAYS if row is None else row.reserve_days,
            "decided_by": None if row is None else row.decided_by_id, "since": None if row is None else row.at}


# --- estoque e indicadores ----------------------------------------------------------------------------------------------------------------

def storage_capacity(city: int) -> Explained:
    from properties.models import Building
    n = Building.objects.filter(kind="public_hospital", lot__neighborhood__city_id=city).count()
    return Calc("base_storage", params.STORAGE_BASE_UNITS).add("hospitals", n * params.STORAGE_PER_HOSPITAL).result()


def food_stock(city: int) -> List[PublicStock]:
    account = account_of(Level.MUNICIPALITY, city)
    return list(PublicStock.objects.filter(account=account, product__food__nutrition_amount__gt=0, quantity__gt=0).select_related("product").order_by("product__key"))


def stored_units(city: int) -> int:
    return sum(r.quantity for r in food_stock(city))


def _nutrition(product_ids) -> Dict[int, Decimal]:
    return dict(FoodProfile.objects.filter(product_id__in=product_ids).values_list("product_id", "nutrition_amount"))


def city_flow(city: int, at: int, days: int = params.WINDOW_DAYS) -> Dict[str, Any]:
    """O que aconteceu na janela: refeições, custo, quem pagou."""
    account, rows = account_of(Level.MUNICIPALITY, city).pk, HospitalStay.objects.filter(city_id=city)
    fed = rows.filter(feeding=FED, fed_at__gt=at - days * DAY, fed_at__lte=at).aggregate(
        n=Count("pk"), units=Sum("units"), cost=Sum("cost_cents"), patient=Sum("patient_paid_cents"), own=Sum("cost_cents", filter=Q(payer_account=account)), own_patient=Sum("patient_paid_cents", filter=Q(payer_account=account)))
    missed = rows.filter(feeding=UNSERVED, malnutrition=True, until__gt=at - days * DAY, until__lte=at + DAY).count()
    out = {k: v or 0 for k, v in fed.items()}
    return {"served": out["n"], "missed": missed, "units": out["units"], "cost_cents": out["cost"], "patient_cents": out["patient"], "municipality_cents": out["own"] - out["own_patient"],
            "others_cents": out["cost"] - out["patient"] - (out["own"] - out["own_patient"])}


def indicators(city: int, now: Optional[int] = None) -> Dict[str, Any]:
    """Cobertura, consumo e risco de faltar comida (3.4). Tudo público."""
    now = game_clock.now() if now is None else now
    stock, flow, rule, capacity = food_stock(city), city_flow(city, now), policy_of(city), storage_capacity(city)
    units, per_day = sum(r.quantity for r in stock), Decimal(flow["units"]) / params.WINDOW_DAYS
    coverage = None if not per_day else (Decimal(units) / per_day).quantize(Decimal("0.1"), rounding=ROUND_FLOOR)
    # Quem ficou sem comida também é demanda: sem isto, o hospital que não serviu ninguém na semana aparecia com "nada a repor" (ensaio de 2026-12-28, com 40 internados e um pão na fábrica).
    meal = Decimal(flow["units"]) / flow["served"] if flow["served"] else Decimal(1)
    demand = (Decimal(flow["units"]) + flow["missed"] * meal) / params.WINDOW_DAYS
    target = int((demand * rule["reserve_days"]).to_integral_value(rounding=ROUND_CEILING))
    waiting = HospitalStay.objects.filter(city_id=city, feeding=WAITING).count()
    if coverage is None:
        risk = "no_consumption" if units or not (waiting or flow["missed"]) else "critical"
    else:
        risk = "critical" if coverage < params.RISK_CRITICAL_DAYS else "low_reserve" if coverage < rule["reserve_days"] else "covered"
    return {"policy": rule, "stock": [{"product": r.product.name, "quantity": r.quantity, "value_cents": r.value_cents} for r in stock], "stored": units, "capacity": capacity, "consumption_per_day": per_day.quantize(Decimal("0.1")), "demand_per_day": demand.quantize(Decimal("0.1")),
            "coverage_days": coverage, "target_units": target, "missing_units": max(0, target - units), "risk": risk, "waiting": waiting, "flow": flow, "advances_owed_cents": advances_owed(city), "qol": bonus_row(city, now)}


# --- ações do Prefeito -----------------------------------------------------------------------------------------------------------------------

def policy_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != POLICY_KEYS or not _pos(target["city"]) or any(not isinstance(target[k], int) or isinstance(target[k], bool) for k in ("copay_percent", "reserve_days")):
        return refuse("INVALID_PARAMS", expected=sorted(POLICY_KEYS))
    if not City.objects.filter(pk=target["city"]).exists():
        return refuse("CITY_NOT_FOUND", city=target["city"])
    refusal = authority_refusal(actor_id, Level.MUNICIPALITY, target["city"])
    if refusal is not None:
        return refusal
    if not 0 <= target["copay_percent"] <= params.COPAY_MAX_PERCENT:
        return refuse("INVALID_COPAY", max=params.COPAY_MAX_PERCENT)
    if not 0 <= target["reserve_days"] <= params.MAX_RESERVE_DAYS:
        return refuse("INVALID_RESERVE", max=params.MAX_RESERVE_DAYS)
    current = policy_of(target["city"])
    if current["since"] is not None and (current["copay_percent"], current["reserve_days"]) == (target["copay_percent"], target["reserve_days"]):
        return refuse("NOTHING_CHANGES")
    per_day = Decimal(city_flow(target["city"], game_clock.now())["units"]) / params.WINDOW_DAYS
    capacity = int(storage_capacity(target["city"]).value)
    if per_day * target["reserve_days"] > capacity:
        return refuse("RESERVE_ABOVE_STORAGE", capacity=capacity, required=int((per_day * target["reserve_days"]).to_integral_value(rounding=ROUND_CEILING)))
    return None


def set_policy(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=actor_id))
        refusal = policy_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        HospitalPolicy.objects.create(city_id=target["city"], copay_percent=target["copay_percent"], reserve_days=target["reserve_days"], decided_by_id=actor_id, at=game_clock.now())
        return ActionResult(True, "OK", {"city": target["city"], "copay_percent": target["copay_percent"], "reserve_days": target["reserve_days"]})


def purchase_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != BUY_KEYS or not all(_pos(v) for v in target.values()):
        return refuse("INVALID_PARAMS", expected=sorted(BUY_KEYS))
    if not City.objects.filter(pk=target["city"]).exists():
        return refuse("CITY_NOT_FOUND", city=target["city"])
    refusal = authority_refusal(actor_id, Level.MUNICIPALITY, target["city"], essential=True)
    if refusal is not None:
        return refusal
    offer = Offer.objects.select_related("product__food").filter(pk=target["offer"], status="open", company__type="retail").first()
    if offer is None:
        return refuse("OFFER_NOT_OPEN")
    if not getattr(getattr(offer.product, "food", None), "nutrition_amount", None):
        return refuse("NOT_FOOD", product=offer.product.key)
    from companies.services import owner_of
    from politics.rules import mandate_of
    owner = owner_of(offer.company_id)
    if owner is not None and mandate_of(owner) is not None:                    # 06.23: a mesma vedação dos contratos públicos
        return refuse("CONFLICT_OF_INTEREST")
    if target["quantity"] > offer.remaining:
        return refuse("QUANTITY_NOT_AVAILABLE", available=offer.remaining)
    free = int(storage_capacity(target["city"]).value) - stored_units(target["city"])
    if target["quantity"] > free:
        return refuse("PUBLIC_STORAGE_FULL", free=max(0, free), required=target["quantity"])
    total, now = target["quantity"] * offer.unit_price_cents, game_clock.now()
    available = ledger.available_of(account_of(Level.MUNICIPALITY, target["city"]).pk)
    if available < total:
        return refuse("INSUFFICIENT_FUNDS", required=total, available=available)
    room = plans.area_headroom(target["city"], Area.HEALTH, now)
    return None if room is None or room >= total else refuse("AREA_BUDGET_EXCEEDED", area=Area.HEALTH.value, available=room, required=total)


def buy_food(actor_id: Any, target: Any) -> ActionResult:
    try:
        with transaction.atomic():
            list(Player.objects.select_for_update().filter(pk=actor_id))
            refusal = purchase_refusal(actor_id, target)
            if refusal is not None:
                return refusal
            account = account_of(Level.MUNICIPALITY, target["city"])
            bought = offers.buy_for_government(account.pk, target["offer"], target["quantity"], destination=f"public_stock:{account.pk}")
            if not bought.ok:
                raise offers._Undo(bought)
            moved = procurement.move_stock(account.pk, bought.detail["product"], target["quantity"], PublicStockOperation.EMERGENCY, key=f"{bought.detail['ledger_key']}:public", reference_kind="market_offer",
                                           reference_id=target["offer"], value_cents=bought.detail["total_cents"])
            if not moved.ok:
                raise offers._Undo(moved)
            return ActionResult(True, "OK", {"city": target["city"], "product": bought.detail["product"], "quantity": target["quantity"], "total_cents": bought.detail["total_cents"], "stored": stored_units(target["city"])})
    except offers._Undo as undo:
        return undo.result


# --- assistência emergencial e QoL ------------------------------------------------------------------------------------------------------------

def advances_owed(city: int) -> int:
    """O que o Município ainda deve ao Estado e à União por atendimentos adiantados."""
    account = Account.objects.filter(kind="municipality", owner_id=city).values_list("pk", flat=True).first()
    s = Obligation.objects.filter(debtor_id=account, reference_kind=ADVANCE, status=ObligationStatus.OPEN.value).aggregate(d=Sum("amount_due"), p=Sum("amount_paid"))
    return (s["d"] or 0) - (s["p"] or 0)


def bonus_for(city: int, at: int) -> Explained:
    flow = city_flow(city, at)
    if not flow["served"] or not flow["cost_cents"] or advances_owed(city):
        return Calc("health_bonus_max", params.QOL_MAX_BONUS).mul("advance_not_returned" if advances_owed(city) else "nobody_served", 0).result(at)
    return (Calc("health_bonus_max", params.QOL_MAX_BONUS).mul("municipal_participation", Decimal(flow["municipality_cents"]) / flow["cost_cents"])
            .mul("patients_served", Decimal(flow["served"]) / (flow["served"] + flow["missed"])).result(at))


def refresh(at: int) -> int:
    """Uma vez por dia, para todas as cidades: o benefício que vale até a próxima virada."""
    n = 0
    for city in City.objects.order_by("pk").values_list("pk", flat=True):
        found = bonus_for(city, at)
        _, new = CityHealth.objects.get_or_create(city_id=city, at=at, defaults={"bonus": found.value.quantize(Decimal("0.0001")), "explained": found.to_dict()})
        n += new
    return n


@prepared
def _bonus(city_id, at):
    return CityHealth.objects.filter(city_id=city_id, at__lte=at).order_by("-at").values_list("bonus")[:1]


def bonus_row(city: int, at: int) -> Optional[CityHealth]:
    return CityHealth.objects.filter(city_id=city, at__lte=at).order_by("-at").first()


def qol_bonus(player: Player, at: int) -> Optional[Decimal]:
    from politics.rules import residence_city
    city = residence_city(player.pk)
    if city is None:
        return None
    found = steady_once(("city_health", city, at // DAY), lambda: first([b for b, in _bonus(city, at)]))
    return found or None
