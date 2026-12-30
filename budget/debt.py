"""
Limite de endividamento, inadimplência pública e responsabilidade (mandato do GD de 2026-12-27, partes 6.1 a 6.5; 09 §19-25; referência `design/09b`).

  LIMITE (6.4)  base = receita média dos últimos 90 dias, em 30 dias. Governo com menos de 90 dias de histórico: os dias que não existiram contam como receita ZERO (divide-se sempre
                por 90); é determinístico, conservador e cresce sozinho. teto = min(lei% × base, base − despesa obrigatória em 30 dias − contratos a pagar em 30 dias).
                Já usado: principal e juros dos títulos em aberto (os oferecidos também) + obrigações em atraso.
  INADIMPLÊNCIA (6.2)  título vencido sem pagar, ou qualquer dívida aberta há mais de `DEFAULT_GRACE_DAYS`. Bloqueia título novo e despesa discricionária não essencial. Folhas, saúde e escola
                seguem: quem as paga nunca consulta este módulo. O episódio fica registrado (`FiscalDefault`) e vira notícia uma vez.
  RESPONSABILIDADE (6.3)  quem contratou = o ator da decisão de emissão; quem administrava quando estourou = o titular naquele dia. São colunas diferentes, e nada se apaga entre mandatos.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from django.db.models import Sum

from core import clock as game_clock
from core.readscope import memo
from core.breakdown import Calc, Explained
from ledger.constants import REMUNERATION_NATURES, Nature, ObligationStatus
from ledger.models import Entry, Obligation
from ledger.money import competence_day_of
from players.services import ActionResult

from . import fiscal, params
from .authority import OfficeConflict, holder_of
from .constants import BondStatus, Level
from .govs import account_of, ref, refuse
from .models import Bond, FiscalDefault

MANDATORY = frozenset({n.value for n in REMUNERATION_NATURES} | {Nature.BOND_INTEREST.value, Nature.PENALTY.value, Nature.INDEMNITY.value})


def _per_30(total: int) -> int:
    return total * 30 // params.DEBT_AVERAGE_DAYS


def contracts_due(level: Level, ident: int, occurrences: int = 30) -> int:
    from contracts.commitments import committed_outflow
    from contracts.constants import PartyKind
    return committed_outflow(PartyKind.GOVERNMENT, account_of(level, ident).pk, occurrences)


def outstanding(level: Level, ident: int) -> int:
    """Principal e juros do que já foi vendido e do que está à venda."""
    s = Bond.objects.filter(level=level.value, territory_id=ident, status__in=(BondStatus.OFFERED.value, BondStatus.ACTIVE.value)).aggregate(p=Sum("principal_cents"), i=Sum("interest_cents"))
    return (s["p"] or 0) + (s["i"] or 0)


def room(level: Level, ident: int, at: Optional[int] = None) -> Explained:
    """Quanto (principal + juros) o governo ainda pode contratar. Os passos são a explicação que a tela mostra."""
    at = game_clock.now() if at is None else at
    today, account = competence_day_of(at), account_of(level, ident)
    first = today - params.DEBT_AVERAGE_DAYS + 1
    base = _per_30(fiscal.flows(account.pk, first, today).revenue)
    duty = _per_30(Entry.objects.filter(from_account_id=account.pk, competence_day__gte=first, competence_day__lte=today, nature__in=MANDATORY).aggregate(s=Sum("amount"))["s"] or 0)
    legal = int(base * params.debt_limit_pct() / 100)
    contracts = contracts_due(level, ident)
    calc = Calc("debt_law_limit", legal).cap("payment_capacity", max(0, base - duty - contracts))
    return calc.add("bonds_outstanding", -outstanding(level, ident)).add("pending_obligations", -_pending(account.pk)).floor("no_room", 0).result(at)


def _pending(account_id: int) -> int:
    s = Obligation.objects.filter(debtor_id=account_id, status=ObligationStatus.OPEN.value).aggregate(d=Sum("amount_due"), p=Sum("amount_paid"))
    return (s["d"] or 0) - (s["p"] or 0)


def due_soon(level: Level, ident: int, days: int, at: int) -> int:
    """Compromissos já assumidos que vencem em `days` dias: dívida aberta, títulos a vencer e contratos em vigor."""
    bonds = Bond.objects.filter(level=level.value, territory_id=ident, status=BondStatus.ACTIVE.value, due_day__lte=competence_day_of(at) + days).aggregate(p=Sum("principal_cents"), i=Sum("interest_cents"))
    return _pending(account_of(level, ident).pk) + (bonds["p"] or 0) + (bonds["i"] or 0) + contracts_due(level, ident, days)


def limit_refusal(level: Level, ident: int, owed_cents: int) -> Optional[ActionResult]:
    left = room(level, ident)
    return None if owed_cents <= int(left.value) else refuse("DEBT_LIMIT", required=owed_cents, available=int(left.value), explained=left.to_dict())


# --- inadimplência ---------------------------------------------------------------------------------------------------------------------

@memo
def default_since(level: Level, ident: int, at: Optional[int] = None) -> Optional[int]:
    """Desde quando o governo está inadimplente; None = em dia."""
    at = game_clock.now() if at is None else at
    rows = Obligation.objects.filter(debtor_id=account_of(level, ident).pk, status=ObligationStatus.OPEN.value)
    late = rows.filter(reference_kind="public_bond").order_by("created_at").values_list("created_at", flat=True).first()
    old = rows.filter(created_at__lte=at - params.DEFAULT_GRACE_DAYS * 86_400).order_by("created_at").values_list("created_at", flat=True).first()
    return min((x for x in (late, None if old is None else old + params.DEFAULT_GRACE_DAYS * 86_400) if x is not None), default=None)


def discretionary_refusal(level: Level, ident: int) -> Optional[ActionResult]:
    """Porta de TODA despesa que o governante pode deixar para depois: obra nova, repasse voluntário, vaga militar."""
    since = default_since(level, ident)
    return None if since is None else refuse("GOVERNMENT_IN_DEFAULT", government=ref(level, ident), since=since)


def _holder(level: Level, ident: int) -> Optional[int]:
    try:
        return holder_of(level, ident)
    except OfficeConflict:
        return None


def contractors(level: Level, ident: int) -> Dict[str, int]:
    """{jogador que contratou: quanto do que está vencido é dele}."""
    out: Dict[str, int] = {}
    for b in Bond.objects.filter(level=level.value, territory_id=ident, status=BondStatus.OVERDUE.value).select_related("decision"):
        out[str(b.decision.actor_id)] = out.get(str(b.decision.actor_id), 0) + b.principal_cents + b.interest_cents
    return out


def track(at: int) -> Dict[str, int]:
    """Uma vez por dia, depois das quitações: abre e encerra os episódios de inadimplência."""
    from geography.models import City, State
    opened = closed = 0
    running = {(d.level, d.territory_id): d for d in FiscalDefault.objects.filter(ended_at=None)}
    debtors = set(Obligation.objects.filter(status=ObligationStatus.OPEN.value, debtor__kind__in=("union", "state", "municipality")).values_list("debtor__kind", "debtor__owner_id").distinct())
    for key in sorted(debtors | set(running)):
        level, ident = Level(key[0]), key[1]
        since = default_since(level, ident, at)
        if since is not None and key not in running:
            row = FiscalDefault.objects.create(level=key[0], territory_id=ident, started_at=since, detected_at=at, owed_cents=_pending(account_of(level, ident).pk),
                                               manager_id=_holder(level, ident), contractors=contractors(level, ident))
            name = "União" if level is Level.UNION else (State if level is Level.STATE else City).objects.values_list("name", flat=True).get(pk=ident)
            from history import news
            news.government_default(row.pk, name, at)
            opened += 1
        elif since is None and key in running:
            FiscalDefault.objects.filter(pk=running[key].pk).update(ended_at=at)
            closed += 1
    return {"defaults_opened": opened, "defaults_closed": closed}


def history(level: Level, ident: int, limit: int = 20) -> List[Dict[str, Any]]:
    """Episódios públicos: desde quando, até quando, quem contratou e quem administrava."""
    return [{"since": d.started_at, "until": d.ended_at, "owed_cents": d.owed_cents, "manager": d.manager_id, "contractors": {int(k): v for k, v in d.contractors.items()}}
            for d in FiscalDefault.objects.filter(level=level.value, territory_id=ident).order_by("-pk")[:limit]]
