"""
Histórico fiscal por mandato (mandato do GD de 2026-12-27, 6.3): o que cada governante decidiu e o que administrou, separados.

  CONTRATOU: títulos emitidos por ELE (o ator da decisão), mesmo que vençam no mandato de outro.
  HERDOU: o que já estava devido no dia da posse. DEIXOU: o que estava devido ao sair (ou agora).
  ADMINISTROU: receita, gasto e inadimplências que COMEÇARAM no mandato, com a parte que ele mesmo contratou.
Tudo é recontado dos registros (títulos, razão, episódios): nada é guardado, então nada pode ser apagado nem divergir.
"""
from __future__ import annotations

from typing import Any, Dict, List

from core import clock as game_clock
from django.db.models import F, Q, Sum
from ledger.money import competence_day_of

from . import fiscal
from .constants import BondStatus, Level
from .govs import account_of
from .models import Bond, FiscalDefault

LEVELS = {"president": Level.UNION, "governor": Level.STATE, "mayor": Level.MUNICIPALITY}
_LIVE = Q(status__in=(BondStatus.ACTIVE.value, BondStatus.OVERDUE.value, BondStatus.REDEEMED.value))


def _owed(level: Level, ident: int, at: int) -> int:
    """Principal e juros dos títulos vendidos até `at` e ainda não quitados naquele instante."""
    return Bond.objects.filter(_LIVE, Q(closed_at__isnull=True) | Q(closed_at__gt=at), level=level.value, territory_id=ident, bought_at__lte=at).aggregate(s=Sum(F("principal_cents") + F("interest_cents")))["s"] or 0


def of_mandate(m) -> Dict[str, Any]:
    level = LEVELS[m.office]
    now = game_clock.now()
    end, ident = m.ended_at or now, m.territory
    issued = Bond.objects.filter(_LIVE, level=level.value, territory_id=ident, decision__actor_id=m.holder_id, offered_at__gte=m.started_at, offered_at__lte=end)
    totals = issued.aggregate(p=Sum("principal_cents"), i=Sum("interest_cents"))
    flow = fiscal.flows(account_of(level, ident).pk, competence_day_of(m.started_at), competence_day_of(end))
    defaults = [{"since": d.started_at, "until": d.ended_at, "owed_cents": d.owed_cents, "own_cents": d.contractors.get(str(m.holder_id), 0)}
                for d in FiscalDefault.objects.filter(level=level.value, territory_id=ident, started_at__gte=m.started_at, started_at__lte=end).order_by("pk")]
    later = FiscalDefault.objects.filter(level=level.value, territory_id=ident, started_at__gt=end, contractors__has_key=str(m.holder_id)) if m.ended_at else []
    return {"mandate": m.pk, "level": level.value, "territory": ident, "since": m.started_at, "until": m.ended_at, "contracted_cents": (totals["p"] or 0) + (totals["i"] or 0), "contracted_bonds": issued.count(),
            "inherited_cents": _owed(level, ident, m.started_at), "left_cents": _owed(level, ident, end), "revenue_cents": flow.revenue, "expense_cents": flow.expense, "defaults": defaults,
            "defaults_after": [{"since": d.started_at, "own_cents": d.contractors[str(m.holder_id)]} for d in later]}


def of_player(player_id: int, limit: int = 10) -> List[Dict[str, Any]]:
    from politics.models import Mandate
    return [of_mandate(m) for m in Mandate.objects.filter(holder_id=player_id, office__in=LEVELS).order_by("-started_at")[:limit]]


def of_government(level: Level, ident: int, limit: int = 10) -> List[Dict[str, Any]]:
    from politics.models import Mandate
    office = next(o for o, x in LEVELS.items() if x is level)
    return [{"holder": m.holder_id, **of_mandate(m)} for m in Mandate.objects.select_related("holder").filter(office=office, territory=ident).order_by("-started_at")[:limit]]
