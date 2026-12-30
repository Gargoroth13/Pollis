"""
Imposto sobre a propriedade (IPTU; 11 §11.3: 0% a 50% ao ano, padrão 1%; 09 §45: a receita é da cidade do imóvel). R-04, mandato do GD de 2026-12-30: PROVISÓRIO.

  quando     uma vez por período de `PROPERTY_TAX_PERIOD_DAYS` dias de jogo, no mesmo dia para o país inteiro
  sobre quê  a avaliação do lote com o que há nele (`valuation.value_of`: a mesma do leilão público e da tela do imóvel)
  quanto     avaliação × alíquota anual em vigor × dias do período ÷ 365, arredondado para baixo
  de quem    o proprietário no dia da cobrança, jogador ou empresa. Imóvel de governo não paga
  sem caixa  vira obrigação com o Município, como qualquer dívida (24 §24.9): a empresa entra em inadimplência pelas regras do 25; ninguém perde o imóvel por isto

DESLIGADO no jogo (`PROPERTY_TAX_ENABLED`) até os ensaios medirem o efeito: a lei existe e pode ser votada, mas nada é cobrado. Um ensaio liga com `{"properties.property_tax": true}`.
"""
from __future__ import annotations

from decimal import ROUND_FLOOR, Decimal
from typing import Any, Dict, Optional

from core import clock as game_clock, experimental, ticks
from core.breakdown import Calc, Explained
from core.ticks import TickKind
from ledger import obligations, services as ledger
from ledger.constants import AccountKind, Nature
from ledger.models import Entry, Obligation
from ledger.money import competence_day_of
from legislation.laws import in_force_value

from . import params, valuation
from .constants import OwnerKind
from .models import LotTitle

TICK_NAME, EXPERIMENT, REFERENCE_KIND = "properties_property_tax", "properties.property_tax", "property_tax"


def _switch(value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError("esperado verdadeiro ou falso")
    return value


experimental.declare(EXPERIMENT, _switch, "cobra o IPTU", "R-04; mandato do GD de 2026-12-30")


def enabled() -> bool:
    chosen = experimental.value(EXPERIMENT)
    return params.PROPERTY_TAX_ENABLED if chosen is None else chosen


def yearly_percent() -> Decimal:
    return Decimal(in_force_value("property_tax", "percent", params.PROPERTY_TAX_PERCENT))


def bill(lot_id: int, now: Optional[int] = None) -> Explained:
    """A conta de um período, com cada fator. Serve à cobrança e à tela."""
    now = game_clock.now() if now is None else now
    calc = Calc("lot_value", valuation.value_of(lot_id, now)[0]).mul("property_tax_law", yearly_percent() / 100).mul("days_of_the_year", Decimal(params.PROPERTY_TAX_PERIOD_DAYS) / 365)
    calc.add("round", calc.value.to_integral_value(rounding=ROUND_FLOOR) - calc.value)
    return calc.result(now)


def next_charge_day(today: int) -> int:
    return (today // params.PROPERTY_TAX_PERIOD_DAYS + 1) * params.PROPERTY_TAX_PERIOD_DAYS


def _destination(city_id: int, now: int) -> int:
    """O Município do imóvel; ou a retenção, se uma ação militar segura a arrecadação da cidade (19)."""
    routed = ledger.route_tax(("city", city_id), now)
    if routed.ok and routed.detail["destination"] == "retention":
        return routed.detail["account_id"]
    return ledger.get_or_create_account(AccountKind.MUNICIPALITY, city_id).pk


def charge(day: int, now: int) -> Dict[str, int]:
    """Cobra o período que começa em `day`. Pode rodar de novo: cada lote paga uma vez por período."""
    period, out = day // params.PROPERTY_TAX_PERIOD_DAYS, {"charged": 0, "owed": 0, "cents": 0}
    for title in LotTitle.objects.select_related("lot__neighborhood").filter(owner_kind__in=(OwnerKind.PLAYER.value, OwnerKind.COMPANY.value)).order_by("lot_id"):
        key = f"property_tax:{title.lot_id}:{period}"
        if Entry.objects.filter(transaction__key=key).exists() or Obligation.objects.filter(key=key).exists():
            continue
        found = bill(title.lot_id, now)
        amount = int(found.value)
        if amount <= 0:
            continue
        payer = ledger.player_account(title.owner_id).pk if title.owner_kind == OwnerKind.PLAYER.value else ledger.get_or_create_account(AccountKind.COMPANY, title.owner_id).pk
        to, reference = _destination(title.lot.neighborhood.city_id, now), f"{title.lot_id}:{period}"
        if ledger.available_of(payer) >= amount:
            res = ledger.transfer(payer, to, amount, Nature.TAX_PROPERTY, key=key, reference_kind=REFERENCE_KIND, reference_id=reference, at=now, operation="property_tax", explained=found.to_dict())
            out["charged"] += 1
        else:
            res = obligations.open_obligation(payer, to, amount, Nature.TAX_PROPERTY, key=key, reference_kind=REFERENCE_KIND, reference_id=reference, competence_day=day, at=now)
            out["owed"] += 1
        if not res.ok:
            raise RuntimeError(f"IPTU do lote {title.lot_id}: {res.code} {res.detail}")
        out["cents"] += amount
    return out


def _daily(tick, ctx) -> Optional[Dict[str, int]]:
    day = competence_day_of(tick.at)
    return charge(day, tick.at) if enabled() and day % params.PROPERTY_TAX_PERIOD_DAYS == 0 and yearly_percent() > 0 else None


def register() -> None:
    ticks.register(ticks.WORLD, TickKind.DAILY, TICK_NAME, priority=66)(_daily)
