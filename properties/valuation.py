"""
Avaliação objetiva de um lote (D-12, decisão do GD de 2026-12-24): a mesma conta para a liquidação e para o lance mínimo de um leilão público.

  1. referência de mercado válida: mediana das vendas e leilões recentes de imóveis comparáveis (mesma categoria de lote e mesmo tipo de prédio), na mesma cidade e, sem o bastante nela, no
     mesmo Estado; só entre partes não relacionadas, uma por lote (revender o mesmo lote várias vezes não pesa mais) e com um número mínimo de negócios;
  2. senão, avaliação parametrizada: terreno pela categoria + o que está construído nele, pelos trabalhos que a obra exige, na moeda do salário mínimo em vigor.

O último preço pago pelo próprio lote não é avaliação: só entra, como qualquer outro negócio, na mediana. Ninguém escolhe nada: a função recebe só o lote e o instante, e explica a conta (20).
"""
from __future__ import annotations

from decimal import ROUND_CEILING, Decimal
from statistics import median
from typing import Any, Dict, Optional, Tuple

from companies import legal
from companies.params import CONSTRUCTION_PROJECTS
from companies.related import controllers
from core.breakdown import Calc, Explained
from geography.models import Lot, ResourceDeposit

from . import params
from .constants import TitleReason
from .models import Building, TitleEvent

MARKET, PARAMETRIC = "property_market", "property_parametric"


def _building_of(lot_id: int) -> Optional[Building]:
    return Building.objects.filter(lot_id=lot_id).first()


def market_reference(lot: Lot, now: int) -> Tuple[Optional[Explained], Dict[str, Any]]:
    """Mediana dos negócios comparáveis. (None, motivo) quando não há o bastante."""
    building = _building_of(lot.pk)
    since = now - params.VALUATION_WINDOW_SECONDS
    why: Dict[str, Any] = {"min_deals": params.VALUATION_MIN_DEALS}
    for scope, where in (("city", {"lot__neighborhood__city_id": lot.neighborhood.city_id}), ("state", {"lot__neighborhood__city__state_id": lot.neighborhood.city.state_id})):
        rows = TitleEvent.objects.filter(at__gt=since, at__lte=now, reason__in=(TitleReason.AUCTION.value, TitleReason.SALE.value), price_cents__gt=0, lot__category=lot.category, **where)
        rows = rows.filter(lot__building__isnull=True) if building is None else rows.filter(lot__building__kind=building.kind, at__gte=0)
        deals = list(rows.order_by("lot_id", "sequence").values_list("lot_id", "from_kind", "from_id", "to_kind", "to_id", "price_cents"))
        who = controllers([(d[1], d[2]) for d in deals] + [(d[3], d[4]) for d in deals])
        latest = {d[0]: d[5] for d in deals if who[(d[1], d[2])] is None or who[(d[1], d[2])] != who[(d[3], d[4])]}
        why[scope] = {"deals": len(deals), "valid_lots": len(latest)}
        if len(latest) >= params.VALUATION_MIN_DEALS:
            value = Decimal(median(latest.values()))
            return Calc(f"median_of_{scope}_deals", value).result(now), why
    return None, why


def parametric(lot: Lot, now: int) -> Explained:
    """Terreno + depósito + construção, em dias de salário mínimo da lei em vigor."""
    day = legal.minimum_wage()
    calc = Calc("land_days", params.LAND_VALUE_WAGE_DAYS[lot.category]).mul("minimum_wage_day", day)
    deposits = ResourceDeposit.objects.filter(lot=lot).count()
    if deposits:
        calc.add("deposits", deposits * params.DEPOSIT_VALUE_WAGE_DAYS * day)
    building = _building_of(lot.pk)
    if building is not None:
        works = CONSTRUCTION_PROJECTS[building.kind].work_units
        calc.add(f"building:{building.kind}", Decimal(works) / params.VALUATION_WORKS_PER_WAGE_DAY * day)
    return calc.result(now)


def value_of(lot_id: int, now: int) -> Tuple[int, str, Dict[str, Any]]:
    """(centavos, origem da avaliação, detalhamento). Sempre há valor: a conta parametrizada não depende de ter havido negócio."""
    lot = Lot.objects.select_related("neighborhood__city").get(pk=lot_id)
    found, why = market_reference(lot, now)
    source = MARKET if found is not None else PARAMETRIC
    explained = found if found is not None else parametric(lot, now)
    return max(1, int(explained.value.to_integral_value(rounding=ROUND_CEILING))), source, {"explained": explained.to_dict(), "market": why}
