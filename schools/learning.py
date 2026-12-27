"""
A fase escolar e o efeito da escola no aprendizado (03 §13-16; mandato do GD de 2026-12-27, 4.4 e 4.10).

  FASE ESCOLAR  começa com a conta e termina sozinha depois de `phase_days()` dias. Não exige estudo nem nível nenhum: quem não estudou fica só com menos skill. Ao terminar, a matrícula é encerrada
                (`completed`) e fica no histórico.
  ESTUDAR       com curso universitário em andamento: as skills do curso, fator neutro (a universidade não tem qualidade no design).
                na fase escolar: as 3 skills × o multiplicador da qualidade da escola naquele dia.
                depois dela e sem curso: as 3 skills × `SELF_STUDY` (estudo por conta própria, sem escola).
  MULTIPLICADOR reta em dois trechos, pelo modelo escolhido: qualidade 0 → mínimo; `QUALITY_NEUTRAL` (escola 1★ cheia de materiais) → 1; `QUALITY_FULL` (5★ cheia) → máximo. Acima disso, o máximo.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional

from django.db import transaction

from core import clock as game_clock, experimental, ticks
from core.breakdown import Calc, Explained
from core.prepared import first, prepared
from core.readscope import once
from core.timeline import TickKind
from ledger.money import competence_day_of
from players.actions import Action
from players.hooks import ActivityContext, register_activity_provider
from players.models import Player

from . import params, services, university
from .constants import EnrollmentEnd
from .models import Enrollment, QualityDay

PROVIDER, TICK_NAME, DAY = "schools_learning", "schools_phase_end", 86_400
PHASE_PARAM, MODEL_PARAM = "schools.phase_days", "schools.learning_model"


def _days(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 3_650:
        raise ValueError("schools.phase_days = inteiro de 0 a 3650")
    return value


def _model(value: Any) -> str:
    if value not in params.LEARNING_MODELS:
        raise ValueError(f"schools.learning_model = um de {sorted(params.LEARNING_MODELS)}")
    return value


experimental.declare(PHASE_PARAM, _days, "duração da fase escolar numa simulação (no jogo: `params.SCHOOL_PHASE_DAYS`)", "03 §16; mandato de 2026-12-27, 4.10")
experimental.declare(MODEL_PARAM, _model, "modelo A, B, C ou D do efeito da escola, para comparar (no jogo: `params.LEARNING_MODEL`)", "mandato de 2026-12-27, 4.4")


def phase_days() -> int:
    chosen = experimental.value(PHASE_PARAM)
    return params.SCHOOL_PHASE_DAYS if chosen is None else chosen


def phase_ends_at(player: Player) -> int:
    return player.created_at_game + phase_days() * DAY


def multiplier(quality: Decimal, model: Optional[str] = None) -> Explained:
    low, high = params.LEARNING_MODELS[model or experimental.value(MODEL_PARAM) or params.LEARNING_MODEL]
    q, mid, full = Decimal(quality), params.QUALITY_NEUTRAL, params.QUALITY_FULL
    calc = Calc("lowest_learning", low)
    if low < 1:
        calc.add("quality_up_to_neutral", (1 - low) * min(q, mid) / mid)
    return calc.add("quality_above_neutral", (high - max(low, Decimal(1))) * max(Decimal(0), min(q, full) - mid) / (full - mid)).result()


@prepared
def _quality(school_id, day):
    return QualityDay.objects.filter(school_id=school_id, day=day).values_list("quality")[:1]


def quality_today(school_id: int, now: int) -> Decimal:
    day = competence_day_of(now)
    return once(("school_quality", school_id, day), lambda: first([q for q, in _quality(school_id, day)])) or Decimal(0)


def factor_for(player: Player, now: int) -> Dict[str, Any]:
    """{"where": "course"|"school"|"alone", "factor"}: o que Estudar renderia agora."""
    if university.active_course(player.pk) is not None:
        return {"where": "course", "factor": Calc("no_school_effect", 1).result()}
    here = services.current_enrollment(player.pk) if now < phase_ends_at(player) else None
    if here is None:
        return {"where": "alone", "factor": Calc("self_study", params.SELF_STUDY).result()}
    return {"where": "school", "school": here.school_id, "factor": multiplier(quality_today(here.school_id, now))}


def _activity(player: Player, action: Action, now: int) -> Optional[ActivityContext]:
    if action is not Action.STUDY:
        return None
    row = university.active_course(player.pk)
    if row is not None:
        return ActivityContext(skills=tuple(s.value for s in university.COURSES[row.course].skills))
    return ActivityContext(school_quality=factor_for(player, now)["factor"].value)


def finish_phase(at: int) -> List[int]:
    """Encerra a matrícula de quem completou o período. Idempotente. Quem ainda não processou o próprio tempo não precisa: a conta é a idade da conta."""
    out = []
    for pk, player_id in Enrollment.objects.filter(ended_at__isnull=True, player__created_at_game__lte=at - phase_days() * DAY).order_by("player_id").values_list("pk", "player_id"):
        with transaction.atomic():
            list(Player.objects.select_for_update().filter(pk=player_id))
            row = Enrollment.objects.filter(pk=pk, ended_at__isnull=True).first()
            if row is not None:
                Enrollment.objects.filter(pk=pk).update(ended_at=max(at, row.started_at), end_reason=EnrollmentEnd.COMPLETED.value)
                out.append(player_id)
    return out


def view(player: Player, now: Optional[int] = None) -> Dict[str, Any]:
    now = game_clock.now() if now is None else now
    ends = phase_ends_at(player)
    return {"in_phase": now < ends, "ends_at": ends, **factor_for(player, now)}


def register() -> None:
    register_activity_provider(PROVIDER, _activity)
    ticks.register(ticks.WORLD, TickKind.DAILY, TICK_NAME, priority=62)(lambda tick, ctx: finish_phase(tick.at))
