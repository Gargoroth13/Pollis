"""
Atividade política, perda por inatividade e progressão de quem governa (06.13 e 06.27; D-13; mandato do GD de 2026-12-27, 5.5 e 5.6).

  ATO RELEVANTE  ação do cargo que mudou alguma coisa (`RELEVANT`): as recusadas não contam, e repetir a MESMA decisão dentro da janela (ligar, desligar, ligar de novo) conta uma vez só. Entrar no jogo, abrir
                 página, trabalhar ou conversar não conta.
  OBRIGAÇÃO      do Prefeito: confirmar o orçamento do ciclo até `PLAN_GRACE_DAYS` dias depois de ele começar. Do Deputado: votar nas propostas que foram a votação. Do Presidente: decidir as que chegaram à sanção.
  PERDE O CARGO  quem passa 7 dias sem ato relevante E (não jogou nesses 7 dias OU deixou obrigação sem cumprir). Quem joga e não deve nada permanece. Depois segue a sucessão normal (06.24), sem crédito de experiência.
  AVISOS         no 3º e no 5º dia, na página inicial dele; o registro fica em `MandateWarning`.
  PROGRESSÃO     na virada do dia, quem está no cargo ganha Inteligência e Carisma (Deputado < Prefeito < Governador < Presidente). Não depende de quantas ações fez, nem de QoL, nem de escola.
"""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Any, Dict, List, Optional

from django.db import transaction
from django.db.models import F

from core import clock as game_clock
from ledger.money import competence_day_of
from players.models import Player
from skills.constants import Skill
from skills.models import PlayerSkill
from skills.services import ensure_skill_rows

from . import params, rules
from .constants import EndReason, Office
from .models import Mandate, MandateSkillGain, MandateWarning, PoliticalAct

RECORDER, DAY = "politics_activity", 86_400
RELEVANT = frozenset({
    "budget_transfer", "confirm_budget_plan", "create_public_work", "cancel_public_work", "open_public_auction", "issue_bond", "withdraw_bond", "set_school_budget", "set_school_salary", "appoint_director", "set_course_price",
    "open_school_expansion", "supply_school", "set_hospital_policy", "buy_hospital_food", "set_army_vacancies", "appoint_officer", "accept_contract", "propose_law", "edit_proposal", "cast_vote", "sanction_proposal", "veto_proposal",
    "adopt_suggestion", "dismiss_suggestion", "suggest_law", "choose_provisional_president", "assign_barracks", "equip_army", "upgrade_barracks"})
VOLATILE = frozenset({"decision", "at", "ledger_key", "funds", "deficit"})           # muda a cada vez sem ser uma decisão diferente


def _fingerprint(action_id: str, detail: Any) -> str:
    kept = {k: v for k, v in detail.items() if k not in VOLATILE} if isinstance(detail, dict) else {}
    return hashlib.sha256(f"{action_id}:{json.dumps(kept, sort_keys=True, default=str)}".encode()).hexdigest()[:40]


def record(player_id: int, action_id: str, result, at: int) -> None:
    """Gravador do Action Registry: roda na transação de toda ação bem-sucedida, e só escreve para quem tem cargo."""
    mandate = rules.mandate_of(player_id)
    if mandate is None:
        return
    if mandate.last_played_at is None or at - mandate.last_played_at >= 3_600:                       # um registro por hora basta para saber se ele joga
        Mandate.objects.filter(pk=mandate.pk).update(last_played_at=at)
    if action_id not in RELEVANT or (action_id == "accept_contract" and not _public_contract(result)):
        return
    mark = _fingerprint(action_id, result.detail)
    if PoliticalAct.objects.filter(mandate=mandate, fingerprint=mark, at__gt=at - params.INACTIVITY_WINDOW_SECONDS).exists():
        return                                                                                          # a mesma decisão de novo não é governo
    PoliticalAct.objects.create(mandate=mandate, action=action_id, fingerprint=mark, at=at)


def _public_contract(result) -> bool:
    from contracts.models import Contract
    return Contract.objects.filter(pk=(result.detail or {}).get("contract"), type="government").exists()


def neglected(mandate: Mandate, now: int) -> List[str]:
    """Obrigações do cargo que venceram e não foram cumpridas."""
    since = max(mandate.started_at, now - params.INACTIVITY_WINDOW_SECONDS)
    if mandate.office == Office.MAYOR.value:
        from budget import periods, plans
        today = competence_day_of(now)
        first, _ = periods.bounds_of(periods.period_of(today))
        if today - max(first, competence_day_of(mandate.started_at)) >= params.PLAN_GRACE_DAYS and (plans.plan_view(mandate.territory, None, now) or {}).get("status") != "confirmed":
            return ["budget_plan_not_confirmed"]
        return []
    if mandate.office == Office.DEPUTY.value:
        from legislation.models import VoteRound
        closed = VoteRound.objects.filter(closed_at__gt=since, closed_at__lte=now).exclude(records__deputy_id=mandate.holder_id)
        return ["votes_missed"] if any(mandate.holder_id in r.seats for r in closed) else []
    if mandate.office == Office.PRESIDENT.value:
        from legislation.models import Proposal
        return ["bills_not_decided"] if Proposal.objects.filter(president_id=mandate.holder_id, decided_by_id=None, decided_at__gt=since, decided_at__lte=now).exists() else []
    return []


def status_of(mandate: Mandate, now: Optional[int] = None) -> Dict[str, Any]:
    now = game_clock.now() if now is None else now
    last = PoliticalAct.objects.filter(mandate=mandate).order_by("-at").values_list("at", flat=True).first() or mandate.started_at
    played = max(mandate.last_played_at or mandate.started_at, last)
    idle, away = now - last, now - played >= params.INACTIVITY_WINDOW_SECONDS
    late = neglected(mandate, now)
    return {"last_act_at": last, "idle_days": idle // DAY, "limit_days": params.INACTIVITY_WINDOW_SECONDS // DAY, "warning": next((d for d in sorted(params.INACTIVITY_WARNING_DAYS, reverse=True) if idle >= d * DAY), None),
            "away_from_game": away, "neglected": late, "loses_office": idle >= params.INACTIVITY_WINDOW_SECONDS and (away or bool(late))}


def daily(at: int) -> Dict[str, int]:
    """Virada do dia: ganhos de skill, avisos e perda por inatividade."""
    from . import services
    gains = warned = removed = 0
    for m in list(Mandate.objects.filter(ended_at__isnull=True, started_at__lt=at).order_by("pk")):
        with transaction.atomic():
            services._lock_players(services._involved([m.holder_id]))
            m = Mandate.objects.get(pk=m.pk)
            if m.ended_at is not None:
                continue
            state = status_of(m, at)
            if state["loses_office"]:
                services._lose(m, EndReason.INACTIVE, at)
                removed += 1
                continue
            gains += _gain(m, at)
            if state["warning"] is not None and not MandateWarning.objects.filter(mandate=m, days=state["warning"], at__gt=state["last_act_at"]).exists():
                MandateWarning.objects.create(mandate=m, days=state["warning"], at=at, neglected=state["neglected"])
                warned += 1
    return {"gains": gains, "warned": warned, "removed": removed}


def _gain(m: Mandate, at: int) -> int:
    points, day = params.DAILY_SKILL_GAIN[m.office], competence_day_of(at)
    if points is None or MandateSkillGain.objects.filter(player_id=m.holder_id, competence_day=day).exists():
        return 0
    ensure_skill_rows(Player.objects.get(pk=m.holder_id))
    for skill in (Skill.INTELLIGENCE, Skill.CHARISMA):
        PlayerSkill.objects.filter(player_id=m.holder_id, skill=skill.value).update(level=F("level") + points)
    MandateSkillGain.objects.create(mandate=m, player_id=m.holder_id, competence_day=day, points=Decimal(points), at=at)
    return 1
