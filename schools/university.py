"""
Universidade e diplomas (03 §17-23; D-09 do GD, 2026-12-24).

Do design: três cursos com requisitos dados (§18), um curso por vez (§17), duração de cerca de um mês (§19), estudar NÃO é obrigatório para obter o diploma (§20: quem estuda ganha mais skill),
abandonar não apaga nada e permite continuar de onde parou (§22), diploma permanente (§23) e exigido do Presidente (06 §06.3).

  progresso  é o TEMPO de matrícula. Parar congela; voltar continua. O tick diário entrega o diploma a quem completou a duração.
  Estudar    com um curso em andamento desenvolve as skills do curso (§14, §17), no lugar das três da fase escolar (§15).
  custo      o design prevê (§17, §28) e não dá o valor nem quem recebe: enquanto `params.COURSE_COST_CENTS` for None nada é cobrado (NULL ≠ 0; P-08).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

from django.db import transaction

from core import clock as game_clock, ticks
from core.prepared import first, prepared
from core.readscope import memo
from core.timeline import TickKind
from players.actions import Action
from players.hooks import ActivityContext, register_activity_provider
from players.models import Player
from players.services import ActionResult
from skills.constants import Skill
from skills.services import get_levels

from . import params
from .models import CourseEnrollment, Diploma

PROVIDER, TICK_NAME = "schools_university", "schools_diplomas"


@dataclass(frozen=True)
class Course:
    key: str
    name: str
    requirements: Tuple[Tuple[Skill, int], ...]          # 03 §18
    duration_days: int
    @property
    def skills(self) -> Tuple[Skill, ...]:
        """§14: as skills do curso são as que ele pede."""
        return tuple(s for s, _ in self.requirements)


COURSES: Dict[str, Course] = {c.key: c for c in (
    Course("medicine", "Medicina", ((Skill.INTELLIGENCE, 100),), params.COURSE_DAYS),
    Course("engineering", "Engenharia", ((Skill.INTELLIGENCE, 100), (Skill.PHYSICAL, 100)), params.COURSE_DAYS),
    Course("law", "Direito", ((Skill.INTELLIGENCE, 100), (Skill.CHARISMA, 100)), params.COURSE_DAYS),
)}


def _refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


@prepared
def _active(player_id):
    return CourseEnrollment.objects.filter(player_id=player_id, active_since__isnull=False)[:1]


@memo
def active_course(player_id: int) -> Optional[CourseEnrollment]:
    return first(_active(player_id))


def requirements_of(player_id: int, course: Course) -> List[Dict[str, Any]]:
    levels = get_levels(player_id)
    return [{"key": s.value, "have": str(levels[s]), "need": n, "ok": levels[s] >= n} for s, n in course.requirements]


def elapsed(row: CourseEnrollment, now: int) -> int:
    return row.seconds + (max(0, now - row.active_since) if row.active_since is not None else 0)


def enroll_refusal(player_id: int, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"course"} or not isinstance(target["course"], str):
        return _refuse("INVALID_PARAMS")
    course = COURSES.get(target["course"])
    if course is None:
        return _refuse("UNKNOWN_COURSE", allowed=sorted(COURSES))
    if Diploma.objects.filter(player_id=player_id, course=course.key).exists():
        return _refuse("ALREADY_GRADUATED", course=course.key)
    current = active_course(player_id)
    if current is not None:
        return _refuse("ALREADY_IN_A_COURSE", course=current.course)
    checks = requirements_of(player_id, course)
    return None if all(c["ok"] for c in checks) else _refuse("REQUIREMENTS_NOT_MET", requirements=checks)


def enroll(player_id: int, target: Any) -> ActionResult:
    """Matricula, ou retoma o curso de onde parou. Recusas: PLAYER_NOT_FOUND e as de `enroll_refusal`."""
    with transaction.atomic():
        if not list(Player.objects.select_for_update().filter(pk=player_id)):
            return _refuse("PLAYER_NOT_FOUND")
        refusal = enroll_refusal(player_id, target)
        if refusal is not None:
            return refusal
        now = game_clock.now()
        row, created = CourseEnrollment.objects.get_or_create(player_id=player_id, course=target["course"], defaults={"first_enrolled_at": now})
        CourseEnrollment.objects.filter(pk=row.pk).update(active_since=now)
        left = COURSES[row.course].duration_days * 86_400 - row.seconds
        return ActionResult(True, "OK", {"course": row.course, "resumed": not created, "seconds_left": left, "diploma_at": now + left})


def leave_refusal(player_id: int) -> Optional[ActionResult]:
    return None if active_course(player_id) is not None else _refuse("NOT_IN_A_COURSE")


def leave(player_id: int) -> ActionResult:
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=player_id))
        row, now = active_course(player_id), game_clock.now()
        if row is None:
            return _refuse("NOT_IN_A_COURSE")
        done = elapsed(row, now)
        CourseEnrollment.objects.filter(pk=row.pk).update(active_since=None, seconds=done)
        return ActionResult(True, "OK", {"course": row.course, "seconds_kept": done})


def graduate(at: int) -> List[int]:
    """Entrega os diplomas de quem completou a duração até `at`. Idempotente: um diploma por jogador e curso."""
    out = []
    for pk, player_id in list(CourseEnrollment.objects.filter(active_since__isnull=False).order_by("player_id").values_list("pk", "player_id")):
        with transaction.atomic():
            list(Player.objects.select_for_update().filter(pk=player_id))
            row = CourseEnrollment.objects.get(pk=pk)
            need = COURSES[row.course].duration_days * 86_400
            if row.active_since is None or elapsed(row, at) < need:
                continue
            done_at = row.active_since + need - row.seconds
            CourseEnrollment.objects.filter(pk=pk).update(active_since=None, seconds=need)
            Diploma.objects.get_or_create(player_id=player_id, course=row.course, defaults={"at": done_at})
            out.append(player_id)
    return out


def diplomas_of(player_id: int) -> FrozenSet[str]:
    return frozenset(Diploma.objects.filter(player_id=player_id).values_list("course", flat=True))


def _activity(player: Player, action: Action, now: int) -> Optional[ActivityContext]:
    if action is not Action.STUDY:
        return None
    row = active_course(player.pk)
    return None if row is None else ActivityContext(skills=tuple(s.value for s in COURSES[row.course].skills))


def view(player_id: int, now: Optional[int] = None) -> Dict[str, Any]:
    now = game_clock.now() if now is None else now
    rows = {r.course: r for r in CourseEnrollment.objects.filter(player_id=player_id)}
    held = diplomas_of(player_id)
    return {"diplomas": sorted(held), "cost_cents": params.COURSE_COST_CENTS,
            "courses": [{"course": c.key, "name": c.name, "days": c.duration_days, "requirements": requirements_of(player_id, c), "graduated": c.key in held,
                         "active": c.key in rows and rows[c.key].active_since is not None, "days_done": round(elapsed(rows[c.key], now) / 86_400, 1) if c.key in rows else 0} for c in COURSES.values()]}


def register() -> None:
    from politics import rules as politics
    politics.register_diploma_provider(PROVIDER, diplomas_of)                     # 06 §06.3: a exigência é fixa; quem dá o diploma é a universidade
    register_activity_provider(PROVIDER, _activity)
    ticks.register(ticks.WORLD, TickKind.DAILY, TICK_NAME, priority=61)(lambda tick, ctx: graduate(tick.at))
