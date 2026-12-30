"""
Campanha pública temporária (11 §11.6; 09 §36). R-06, mandato do GD de 2026-12-30: PROVISÓRIO. Existe UMA, a de saúde pública; a estrutura serve às outras.

  quem propõe   Presidente: um Estado; Deputado: o país inteiro (11 §11.6.1). Prefeito e Governador sugerem. O processo é o das leis: discussão, votação, sanção, vigor na próxima semana
  o que muda    `percent`% a menos no tempo das internações que COMEÇAM durante a campanha, nas cidades do território
  quanto custa  R$ 10.000 por Estado a cada 30 dias × duração × 2^(percent/50) (11 §11.6.4-5), do caixa federal; o destino é o sumidouro
  como paga     ao entrar em vigor, o valor inteiro fica RESERVADO; sem caixa livre para ele, a campanha não entra em operação. No fim, a reserva vira gasto. A pauta expira sozinha
  conflito      mesmo tipo, mesmo território e períodos sobrepostos: a segunda não entra em operação (a nacional cobre todos os Estados)

DESLIGADA no jogo (`CAMPAIGNS_ENABLED`): sem isto a pauta nem aparece no catálogo. Um ensaio liga com `{"legislation.campaigns": true}`.
"""
from __future__ import annotations

from decimal import ROUND_CEILING, Decimal
from typing import Any, Dict, List, Optional

from django.db.models import Q

from companies.params import ProvisionalRow
from core import experimental, ticks
from core.breakdown import Calc, Explained
from core.ticks import TickKind
from geography.models import City, State
from ledger import services as ledger
from ledger.constants import Nature
from ledger.money import from_reais
from ledger.services import HoldUse

from . import catalog
from .authority import deputies, president
from .common import refuse
from .models import Campaign

PREFIX, NATIONAL, EXPERIMENT, TICK_NAME, REFERENCE_KIND = "campaign_health", "national", "legislation.campaigns", "legislation_campaigns", "campaign"
CAMPAIGNS_ENABLED = False                                            # [PROV]
BASE_COST_CENTS = from_reais(10_000)                                 # 11 §11.6.4: por Estado, a cada 30 dias
SOURCE = "11 §11.6; R-06, mandato do GD de 2026-12-30"


def _switch(value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError("esperado verdadeiro ou falso")
    return value


experimental.declare(EXPERIMENT, _switch, "liga as campanhas públicas (saúde)", SOURCE)


def enabled() -> bool:
    chosen = experimental.value(EXPERIMENT)
    return CAMPAIGNS_ENABLED if chosen is None else chosen


def is_campaign(law_key: str) -> bool:
    return law_key.partition(":")[0] == PREFIX


def _state_of(subject: str) -> Optional[int]:
    kind, _, ident = subject.partition("-")
    return int(ident) if kind == "state" and ident.isdigit() else None


def _proposer(subject: str):
    def check(actor_id: int):
        """11 §11.6.1. None = pode. Quem não formaliza nada já foi recusado antes; aqui só o alcance do cargo."""
        if actor_id == president():
            return None if subject != NATIONAL else refuse("CAMPAIGN_SCOPE_NOT_ALLOWED", scope=subject, why="o Presidente escolhe um Estado")
        return None if actor_id not in deputies() or subject == NATIONAL else refuse("CAMPAIGN_SCOPE_NOT_ALLOWED", scope=subject, why="a campanha de um Deputado é nacional")
    return check


def _spec(subject: str) -> Optional[catalog.LawSpec]:
    if not enabled():
        return None
    state = None if subject == NATIONAL else State.objects.filter(pk=_state_of(subject)).first()
    if state is None and subject != NATIONAL:
        return None
    return catalog.LawSpec(f"{PREFIX}:{subject}", f"Campanha de saúde pública: {'nacional' if state is None else state.name}", (
        catalog.ParamSpec("percent", "decimal", "5", "100", "10"), catalog.ParamSpec("days", "int", 7, 90, 7)), source=SOURCE, temporary=True, proposer=_proposer(subject), on_force=start)


def _keys() -> List[str]:
    return [NATIONAL, *(f"state-{pk}" for pk in State.objects.order_by("pk").values_list("pk", flat=True))] if enabled() else []


def cost(units: int, days: int, percent: Decimal) -> Explained:
    calc = Calc("campaign_base_cost", BASE_COST_CENTS).mul("territories", units).mul("campaign_duration", Decimal(days) / 30).mul("campaign_intensity", Decimal(2) ** (Decimal(percent) / 50))
    calc.add("round", calc.value.to_integral_value(rounding=ROUND_CEILING) - calc.value)
    return calc.result()


def start(law_key: str, values: Dict[str, Any], at: int, proposal) -> Campaign:
    """A pauta entrou em vigor: a campanha começa, ou fica registrado por que não começou."""
    subject = law_key.partition(":")[2]
    state, percent, days = _state_of(subject), Decimal(str(values["percent"])), int(values["days"])
    units = 1 if state is not None else State.objects.count()
    price, ends = cost(units, days, percent), at + days * 86_400
    row = Campaign(kind=PREFIX, state_id=state, percent=percent, units=units, cost_cents=int(price.value), started_at=at, ends_at=ends, proposal=proposal, explained=price.to_dict())
    overlap = Campaign.objects.filter(kind=PREFIX, status=Campaign.ACTIVE, ends_at__gt=at)
    if overlap.filter(Q(state_id__isnull=True) | Q(state_id=state) if state is not None else Q()).exists():
        row.status = Campaign.CONFLICT
        row.save()
        return row
    row.save()
    held = ledger.hold(ledger.union_account().pk, row.cost_cents, key=f"{REFERENCE_KIND}:{row.pk}", reference_kind=REFERENCE_KIND, reference_id=row.pk, at=at)
    if held.ok:
        row.hold_id = held.detail["hold_id"]
    else:
        row.status = Campaign.UNFUNDED
    row.save(update_fields=["hold_id", "status"])
    return row


def finish_due(at: int) -> int:
    """No fim do prazo a reserva vira gasto, com destino ao sumidouro."""
    n = 0
    for row in Campaign.objects.select_for_update().filter(status=Campaign.ACTIVE, ends_at__lte=at).order_by("pk"):
        key = f"{REFERENCE_KIND}:{row.pk}:cost"
        paid = ledger.transfer(ledger.union_account().pk, ledger.sink_account().pk, row.cost_cents, Nature.CAMPAIGN_COST, key=key, reference_kind=REFERENCE_KIND, reference_id=row.pk, at=at,
                               category="health", operation="campaign", uses=(HoldUse(row.hold_id, row.cost_cents),), explained=row.explained)
        if not paid.ok:
            raise RuntimeError(f"campanha {row.pk}: {paid.code} {paid.detail}")
        Campaign.objects.filter(pk=row.pk).update(status=Campaign.FINISHED, ledger_key=key)
        n += 1
    return n


def stay_reduction(city_id: Optional[int], at: int) -> Optional[Decimal]:
    """A fração tirada de uma internação que começa em `at` numa cidade; None sem campanha. Vale a data da internação, não a de quem consulta."""
    if city_id is None:
        return None
    state = City.objects.filter(pk=city_id).values_list("state_id", flat=True).first()
    row = Campaign.objects.filter(kind=PREFIX, status__in=(Campaign.ACTIVE, Campaign.FINISHED), started_at__lte=at, ends_at__gt=at).filter(Q(state_id__isnull=True) | Q(state_id=state)).order_by("pk").first()
    return None if row is None else row.percent / 100


def provisional_table() -> List[ProvisionalRow]:
    return [ProvisionalRow("legislation", "campaigns_enabled", str(CAMPAIGNS_ENABLED), "campanhas públicas no catálogo de pautas", SOURCE)]


def register_family() -> None:
    catalog.register_family(PREFIX, _spec, _keys)


def register() -> None:
    ticks.register(ticks.WORLD, TickKind.DAILY, TICK_NAME, priority=12)(lambda tick, ctx: finish_due(tick.at))
