"""
Universidade e diplomas (03 §17-23; D-09 do GD, 2026-12-24).

Do design: três cursos com requisitos dados (§18), um curso por vez (§17), duração de cerca de um mês (§19), estudar NÃO é obrigatório para obter o diploma (§20: quem estuda ganha mais skill),
abandonar não apaga nada e permite continuar de onde parou (§22), diploma permanente (§23) e exigido do Presidente (06 §06.3).

  progresso  é o TEMPO de matrícula. Parar congela; voltar continua. O tick diário entrega o diploma a quem completou a duração.
  Estudar    com um curso em andamento desenvolve as skills do curso (§14, §17), no lugar das três da fase escolar (§15).
  custo      o Prefeito fixa o preço de cada curso na universidade da cidade dele, dentro do piso e do teto da lei nacional; a receita é do Município (P-08; mandato de 2026-12-27, 4.2). Paga-se
             uma vez, na primeira matrícula, na cidade onde o aluno está; retomar um curso interrompido não custa nada.

Sete cursos (4.5): os três do 03 §18 e mais Pedagogia, Administração, Economia e Arquitetura, com requisitos `[PROV]`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

from django.db import transaction

from budget.authority import authority_refusal
from budget.constants import Level
from budget.govs import account_of
from core import clock as game_clock, ticks
from core.prepared import first, prepared
from core.readscope import memo
from core.timeline import TickKind
from geography.models import City
from ledger import services as ledger
from ledger.constants import Nature
from legislation.laws import in_force_value
from players.models import Player
from players.services import ActionResult
from skills.constants import Skill
from skills.services import get_levels
from travel.models import PlayerLocation

from . import params
from .models import CourseEnrollment, CoursePrice, Diploma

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
    # requisitos [PROV]: Pedagogia é a porta de entrada, porque sem ela não há professor nem Diretor
    Course("pedagogy", "Pedagogia", ((Skill.INTELLIGENCE, 50), (Skill.CHARISMA, 50)), params.COURSE_DAYS),
    Course("administration", "Administração", ((Skill.INTELLIGENCE, 75), (Skill.CHARISMA, 50)), params.COURSE_DAYS),
    Course("economics", "Economia", ((Skill.INTELLIGENCE, 100),), params.COURSE_DAYS),
    Course("architecture", "Arquitetura", ((Skill.INTELLIGENCE, 75), (Skill.PHYSICAL, 50)), params.COURSE_DAYS),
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


# --- preço (4.2) ------------------------------------------------------------------------------------------------------------------------

def price_bounds() -> Tuple[int, int]:
    low = int(in_force_value("course_price", "floor_cents", params.COURSE_PRICE_FLOOR_CENTS))
    return low, max(low, int(in_force_value("course_price", "ceiling_cents", params.COURSE_PRICE_CEILING_CENTS)))


def price_of(city: int, course: str) -> int:
    """O preço de hoje: o do Prefeito, ou o padrão; sempre trazido para dentro da lei em vigor (que pode ter mudado depois da decisão dele)."""
    chosen = CoursePrice.objects.filter(city_id=city, course=course).order_by("-pk").values_list("price_cents", flat=True).first()
    low, high = price_bounds()
    return min(high, max(low, params.COURSE_PRICE_CENTS[course] if chosen is None else chosen))


def price_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"city", "course", "price_cents"} or any(isinstance(target[k], bool) or not isinstance(target[k], int) for k in ("city", "price_cents")):
        return _refuse("INVALID_PARAMS")
    if not 0 < target["city"] < 2 ** 63 or not City.objects.filter(pk=target["city"]).exists():
        return _refuse("CITY_NOT_FOUND", city=target["city"])
    if target["course"] not in COURSES:
        return _refuse("UNKNOWN_COURSE", allowed=sorted(COURSES))
    refusal = authority_refusal(actor_id, Level.MUNICIPALITY, target["city"])
    if refusal is not None:
        return refusal
    low, high = price_bounds()
    if not low <= target["price_cents"] <= high:
        return _refuse("COURSE_PRICE_OUTSIDE_LAW", lowest=low, highest=high)
    return _refuse("NOTHING_CHANGES") if price_of(target["city"], target["course"]) == target["price_cents"] else None


def set_price(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=actor_id))
        refusal = price_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        CoursePrice.objects.create(city_id=target["city"], course=target["course"], price_cents=target["price_cents"], set_by_id=actor_id, at=game_clock.now())
        return ActionResult(True, "OK", dict(target))


def university_city(player_id: int) -> Optional[int]:
    """A universidade é a da cidade onde o jogador está agora."""
    return PlayerLocation.objects.filter(player_id=player_id).values_list("lot__neighborhood__city_id", flat=True).first()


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
    if not all(c["ok"] for c in checks):
        return _refuse("REQUIREMENTS_NOT_MET", requirements=checks)
    if CourseEnrollment.objects.filter(player_id=player_id, course=course.key).exists():
        return None                                                                       # já pagou: continua de onde parou
    price, available = price_of(university_city(player_id), course.key), ledger.available_of(ledger.player_account(player_id).pk)
    return None if available >= price else _refuse("INSUFFICIENT_FUNDS", required=price, available=available)


def enroll(player_id: int, target: Any) -> ActionResult:
    """Matricula, ou retoma o curso de onde parou. Recusas: PLAYER_NOT_FOUND e as de `enroll_refusal`."""
    with transaction.atomic():
        if not list(Player.objects.select_for_update().filter(pk=player_id)):
            return _refuse("PLAYER_NOT_FOUND")
        refusal = enroll_refusal(player_id, target)
        if refusal is not None:
            return refusal
        now = game_clock.now()
        city = university_city(player_id)
        row, created = CourseEnrollment.objects.get_or_create(player_id=player_id, course=target["course"],
                                                              defaults={"first_enrolled_at": now, "city_id": city, "price_cents": price_of(city, target["course"])})
        if created and row.price_cents:
            paid = ledger.transfer(ledger.player_account(player_id).pk, account_of(Level.MUNICIPALITY, city).pk, row.price_cents, Nature.TUITION, key=f"course:{row.pk}", reference_kind="course",
                                   reference_id=row.pk, at=now, actor=f"player:{player_id}", operation="university_course")
            if not paid.ok:
                raise RuntimeError(f"matrícula {row.pk}: {paid.code} {paid.detail}")
        CourseEnrollment.objects.filter(pk=row.pk).update(active_since=now)
        left = COURSES[row.course].duration_days * 86_400 - row.seconds
        return ActionResult(True, "OK", {"course": row.course, "resumed": not created, "city": row.city_id, "paid_cents": row.price_cents if created else 0, "seconds_left": left, "diploma_at": now + left})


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


def grant_diploma(player_id: int, course: str, *, scenario: str, at: int) -> None:
    """Formação de antes do início do jogo (P-16): só para o cenário, com o nome dele gravado no diploma."""
    if not scenario or course not in COURSES:
        raise ValueError("diploma de cenário precisa do nome do cenário e de um curso que existe")
    Diploma.objects.get_or_create(player_id=player_id, course=course, defaults={"at": at, "scenario": scenario})


def view(player_id: int, now: Optional[int] = None) -> Dict[str, Any]:
    now = game_clock.now() if now is None else now
    rows = {r.course: r for r in CourseEnrollment.objects.filter(player_id=player_id)}
    held = diplomas_of(player_id)
    city = university_city(player_id)
    return {"diplomas": sorted(held), "city": city,
            "courses": [{"course": c.key, "name": c.name, "days": c.duration_days, "price_cents": 0 if c.key in rows or city is None else price_of(city, c.key), "requirements": requirements_of(player_id, c), "graduated": c.key in held,
                         "active": c.key in rows and rows[c.key].active_since is not None, "days_done": round(elapsed(rows[c.key], now) / 86_400, 1) if c.key in rows else 0} for c in COURSES.values()]}


def register() -> None:
    from politics import rules as politics
    politics.register_diploma_provider(PROVIDER, diplomas_of)                     # 06 §06.3: a exigência é fixa; quem dá o diploma é a universidade
    ticks.register(ticks.WORLD, TickKind.DAILY, TICK_NAME, priority=61)(lambda tick, ctx: graduate(tick.at))
