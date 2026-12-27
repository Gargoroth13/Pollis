"""
Quem trabalha na escola pública (03 §5.1, §10-12, §24; 06: "Prefeito → nomeia Diretor da escola → Diretor contrata professores e administra a escola").

  Prefeito   nomeia o Diretor e define o salário dele
  Diretor    abre vagas de professor, define os salários, contrata entre os candidatos e dispensa
  Professor  cada Trabalhar rende um bônus de qualidade que vale no dia SEGUINTE, e só nele (§12)

Salários: o de cada Trabalhar, pago pela conta do Município na área de Educação (`WAGE`; `budget.fiscal.AREA_BY_REFERENCE`), com os mesmos limites W/S/T e a mesma pendência de qualquer salário. Quem trabalha na escola não
tem outro emprego, cargo político nem serviço militar (os mesmos guardas de contratação das empresas).

DIPLOMAS (mandato do GD de 2026-12-27, 4.5 e 4.6): professor precisa de Pedagogia; Diretor, de Pedagogia ou Administração. Quem já ocupava o cargo antes da regra continua até sair.

ORÇAMENTO DA ESCOLA (P-10; mandato 4.1): o Prefeito fixa quanto CADA escola pode gastar no ciclo de 30 dias (o mesmo período do orçamento municipal). Vale para salários e materiais. Não depende do número de
alunos. Sem decisão nova, o valor do ciclo anterior se repete. O que não foi gasto não acumula. A soma das escolas não passa da linha de Educação do plano municipal confirmado (os pisos constitucionais
continuam lá, 09 §5). Esgotado o orçamento, a escola não contrata, não compra e ninguém trabalha nela até o próximo ciclo ou até o Prefeito aumentar o valor: nenhum salário nasce sem cobertura.

Escola particular: `private.py`.
PROTOCOLO: jogadores em ordem crescente → escola → contas.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional

from django.db import transaction
from django.db.models import Sum

from budget import periods, plans
from budget.authority import authority_refusal
from budget.constants import Area, Level
from budget.govs import account_of
from companies import jobs, legal, payroll
from companies.services import owner_of
from core import clock as game_clock
from core.breakdown import Calc, Explained
from core.prepared import first, prepared
from core.readscope import steady
from ledger import remuneration, services as ledger
from ledger.constants import Nature, Policy
from ledger.money import competence_day_of
from market import offers
from market.models import Offer
from players.actions import Action
from players.hooks import ActionHookContext, ActivityContext, register_action_hook, register_activity_provider, register_block_provider
from players.models import Player
from players.services import ActionResult
from skills.constants import Skill
from skills.services import get_levels, specialization_value

from . import materials, params
from .constants import MATERIALS_PRODUCT, SchoolKind, StaffKind, StaffStatus
from .models import School, SchoolBudget, SchoolPurchase, StaffApplication, StaffPosition, StaffSalaryChange, TeacherWork

PROVIDER, SPECIALIZATION = "schools_staff", "schools:teacher"
SKILL = Skill.INTELLIGENCE                              # [PROV]: a skill relevante do magistério (01 §1.8 deixa a distribuição por cargo a refinar)


def _refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


def _pos(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 < v < 2 ** 63


@prepared
def _job(player_id):
    return StaffPosition.objects.select_related("school__neighborhood").filter(holder_id=player_id, status=StaffStatus.FILLED.value)[:1]


@steady
def job_of(player_id: int) -> Optional[StaffPosition]:
    return first(_job(player_id))


def director_of(school_id: int) -> Optional[int]:
    return StaffPosition.objects.filter(school_id=school_id, kind=StaffKind.DIRECTOR.value, status=StaffStatus.FILLED.value).values_list("holder_id", flat=True).first()


def _school(school_id: Any):
    s = School.objects.select_related("neighborhood").filter(pk=school_id).first() if _pos(school_id) else None
    if s is None:
        return _refuse("SCHOOL_NOT_FOUND", school=repr(school_id)[:40])
    return s if s.kind == SchoolKind.PUBLIC.value else _refuse("NOT_A_PUBLIC_SCHOOL", school=s.pk)


def daily_cost(school_id: int, extra: Optional[Dict[str, int]] = None) -> int:
    """O máximo que a equipe pode custar num dia: por pessoa, o salário × Trabalhos possíveis, até o teto diário dela (W, S ou T)."""
    rows = [(p.holder_id, p.salary) for p in StaffPosition.objects.filter(school_id=school_id, status=StaffStatus.FILLED.value)]
    return sum(_potential(h, s) for h, s in rows + ([(extra["player"], extra["salary"])] if extra else []))


def _potential(player_id: int, salary: int) -> int:
    from companies.finance import max_works_per_day
    w, s, t = _caps(player_id)
    cap = max(w, s) if t is None else min(max(w, s), t)
    return min(salary * max_works_per_day(), cap)


def _caps(player_id: int):
    return legal.minimum_wage(), int(Decimal(payroll.salary_cap(player_id, SKILL)) * 100), legal.wage_ceiling()


def _employable(player_id: int, kind: StaffKind) -> Optional[ActionResult]:
    if jobs.current_job(player_id) is not None or job_of(player_id) is not None:
        return _refuse("ALREADY_EMPLOYED", player=player_id)
    return jobs.hire_guard_refusal(player_id) or diploma_refusal(player_id, kind)


def diploma_refusal(player_id: int, kind: StaffKind) -> Optional[ActionResult]:
    from . import university
    accepted = params.DIPLOMAS_FOR_STAFF[kind.value]
    return None if university.diplomas_of(player_id) & accepted else _refuse("DIPLOMA_REQUIRED", player=player_id, accepted=sorted(accepted))


# --- orçamento de 30 dias -----------------------------------------------------------------------------------------------------------------

@prepared
def _budget(school_id, period):
    return SchoolBudget.objects.filter(school_id=school_id, period__lte=period).order_by("-period", "-id").values_list("amount_cents")[:1]


def budget_of(school_id: int, period: int) -> Optional[int]:
    """O que vale no ciclo: a última decisão tomada nele ou antes. None = o Prefeito nunca decidiu (≠ 0)."""
    return first([a for a, in _budget(school_id, period)])


def spent_in(school_id: int, period: int) -> int:
    first_day, last_day = periods.bounds_of(period)
    wages = TeacherWork.objects.filter(school_id=school_id, position__isnull=False, competence_day__gte=first_day, competence_day__lte=last_day).aggregate(s=Sum("due"))["s"] or 0
    goods = SchoolPurchase.objects.filter(school_id=school_id, competence_day__gte=first_day, competence_day__lte=last_day).aggregate(s=Sum("total_cents"))["s"] or 0
    return wages + goods


def budget_view(school_id: int, now: Optional[int] = None) -> Dict[str, Any]:
    period = periods.period_of(competence_day_of(game_clock.now() if now is None else now))
    amount, spent = budget_of(school_id, period), spent_in(school_id, period)
    return {"period": period, "last_day": periods.bounds_of(period)[1], "amount_cents": amount, "spent_cents": spent, "left_cents": None if amount is None else amount - spent}


def spending_refusal(school_id: int, cents: int, now: Optional[int] = None) -> Optional[ActionResult]:
    v = budget_view(school_id, now)
    if v["amount_cents"] is None:
        return _refuse("SCHOOL_BUDGET_NOT_SET", school=school_id)
    return None if cents <= v["left_cents"] else _refuse("SCHOOL_BUDGET_EXCEEDED", required=cents, available=max(0, v["left_cents"]))


def _affordable(school: School, player_id: int, salary: int) -> Optional[ActionResult]:
    return spending_refusal(school.pk, daily_cost(school.pk, {"player": player_id, "salary": salary}))


def _salary_ok(v: Any) -> bool:
    return _pos(v) and v <= 10 ** 12


# --- Prefeito -----------------------------------------------------------------------------------------------------------------------------

def _mayor(actor_id: int, school: School) -> Optional[ActionResult]:
    return authority_refusal(actor_id, Level.MUNICIPALITY, school.neighborhood.city_id)


def budget_refusal(actor_id: int, target: Any, now=None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"school", "amount_cents"} or not isinstance(target["amount_cents"], int) or isinstance(target["amount_cents"], bool) or not 0 <= target["amount_cents"] <= 10 ** 12:
        return _refuse("INVALID_PARAMS")
    s = _school(target["school"])
    refusal = s if isinstance(s, ActionResult) else _mayor(actor_id, s)
    if refusal is not None:
        return refusal
    now = game_clock.now() if now is None else now
    view = budget_view(s.pk, now)
    if view["amount_cents"] == target["amount_cents"]:
        return _refuse("NOTHING_CHANGES")
    if target["amount_cents"] < view["spent_cents"]:
        return _refuse("BUDGET_BELOW_SPENT", required=view["spent_cents"])
    city = s.neighborhood.city_id
    others = sum(max(0, budget_view(pk, now)["left_cents"] or 0) for pk in School.objects.filter(kind=SchoolKind.PUBLIC.value, neighborhood__city_id=city).exclude(pk=s.pk).values_list("pk", flat=True))
    room = plans.area_headroom(city, Area.EDUCATION, now)
    new = target["amount_cents"] - view["spent_cents"]
    return None if room is None or others + new <= room else _refuse("AREA_BUDGET_EXCEEDED", area=Area.EDUCATION.value, available=max(0, room - others), required=new)


def set_budget(actor_id: int, target: Any) -> ActionResult:
    with transaction.atomic():
        if isinstance(target, dict) and _pos(target.get("school")):
            list(School.objects.select_for_update().filter(pk=target["school"]))
        refusal = budget_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        now = game_clock.now()
        SchoolBudget.objects.create(school_id=target["school"], period=periods.period_of(competence_day_of(now)), amount_cents=target["amount_cents"], set_by_id=actor_id, at=now)
        return ActionResult(True, "OK", {"school": target["school"], **budget_view(target["school"], now)})


def appoint_refusal(actor_id: int, target: Any, now=None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"school", "player", "salary_cents"} or not _pos(target["player"]) or not _salary_ok(target["salary_cents"]):
        return _refuse("INVALID_PARAMS")
    s = _school(target["school"])
    if isinstance(s, ActionResult):
        return s
    refusal = _mayor(actor_id, s)
    if refusal is not None:
        return refusal
    if not Player.objects.filter(pk=target["player"]).exists():
        return _refuse("PLAYER_NOT_FOUND", player=target["player"])
    if director_of(s.pk) is not None:
        return _refuse("DIRECTOR_ALREADY_APPOINTED", school=s.pk)
    return _employable(target["player"], StaffKind.DIRECTOR) or _affordable(s, target["player"], target["salary_cents"])


def appoint_director(actor_id: int, target: Any) -> ActionResult:
    with transaction.atomic():
        _lock(target, "player")
        refusal = appoint_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        now = game_clock.now()
        p = StaffPosition.objects.create(school_id=target["school"], kind=StaffKind.DIRECTOR.value, salary=target["salary_cents"], status=StaffStatus.FILLED.value, holder_id=target["player"],
                                         opened_by=actor_id, opened_at=now, filled_at=now)
        return ActionResult(True, "OK", {"position": p.pk, "school": p.school_id, "director": p.holder_id})


def _lock(target: Any, *players: str) -> None:
    ids = sorted({target[k] for k in players if isinstance(target, dict) and _pos(target.get(k))})
    list(Player.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
    if isinstance(target, dict) and _pos(target.get("school")):
        list(School.objects.select_for_update().filter(pk=target["school"]))


# --- Diretor -------------------------------------------------------------------------------------------------------------------------------------

def open_refusal(actor_id: int, target: Any, now=None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"school", "salary_cents"} or not _salary_ok(target["salary_cents"]):
        return _refuse("INVALID_PARAMS")
    s = _school(target["school"])
    if isinstance(s, ActionResult):
        return s
    return None if director_of(s.pk) == actor_id else _refuse("NOT_DIRECTOR", school=s.pk)


def open_position(actor_id: int, target: Any) -> ActionResult:
    with transaction.atomic():
        _lock(target)
        refusal = open_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        p = StaffPosition.objects.create(school_id=target["school"], kind=StaffKind.TEACHER.value, salary=target["salary_cents"], status=StaffStatus.OPEN.value, opened_by=actor_id, opened_at=game_clock.now())
        return ActionResult(True, "OK", {"position": p.pk})


def _position(target: Any, status: StaffStatus):
    p = StaffPosition.objects.select_related("school__neighborhood").filter(pk=target["position"]).first() if isinstance(target, dict) and set(target) == {"position"} and _pos(target["position"]) else None
    return p if p is not None and p.status == status.value else None


def apply_refusal(actor_id: int, target: Any, now=None) -> Optional[ActionResult]:
    p = _position(target, StaffStatus.OPEN)
    if p is None:
        return _refuse("POSITION_NOT_OPEN")
    if StaffApplication.objects.filter(position=p, player_id=actor_id, pending=True).exists():
        return _refuse("ALREADY_APPLIED", position=p.pk)
    return _employable(actor_id, StaffKind.TEACHER)


def apply_teacher(actor_id: int, target: Any) -> ActionResult:
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=actor_id))
        refusal = apply_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        row = StaffApplication.objects.create(position_id=target["position"], player_id=actor_id, at=game_clock.now())
        return ActionResult(True, "OK", {"application": row.pk})


def hire_refusal(actor_id: int, target: Any, now=None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"application"} or not _pos(target["application"]):
        return _refuse("INVALID_PARAMS")
    a = StaffApplication.objects.select_related("position__school").filter(pk=target["application"], pending=True).first()
    if a is None or a.position.status != StaffStatus.OPEN.value:
        return _refuse("APPLICATION_NOT_PENDING")
    if director_of(a.position.school_id) != actor_id:
        return _refuse("NOT_DIRECTOR", school=a.position.school_id)
    return _employable(a.player_id, StaffKind.TEACHER) or _affordable(a.position.school, a.player_id, a.position.salary)


def hire_teacher(actor_id: int, target: Any) -> ActionResult:
    with transaction.atomic():
        a = StaffApplication.objects.select_related("position").filter(pk=target["application"]).first() if isinstance(target, dict) and _pos(target.get("application")) else None
        if a is not None:
            list(Player.objects.select_for_update().filter(pk__in=sorted({actor_id, a.player_id})).order_by("pk"))
            list(School.objects.select_for_update().filter(pk=a.position.school_id))
        refusal = hire_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        now = game_clock.now()
        StaffPosition.objects.filter(pk=a.position_id).update(status=StaffStatus.FILLED.value, holder_id=a.player_id, filled_at=now)
        StaffApplication.objects.filter(position_id=a.position_id, pending=True).update(pending=False)
        StaffApplication.objects.filter(player_id=a.player_id, pending=True).update(pending=False)
        return ActionResult(True, "OK", {"position": a.position_id, "teacher": a.player_id})


def salary_refusal(actor_id: int, target: Any, now=None) -> Optional[ActionResult]:
    """O Prefeito muda o salário do Diretor; o Diretor, o dos professores (03 §5.1; mandato 4.1)."""
    if not isinstance(target, dict) or set(target) != {"position", "salary_cents"} or not _salary_ok(target["salary_cents"]):
        return _refuse("INVALID_PARAMS")
    p = _position({"position": target["position"]}, StaffStatus.FILLED) or _position({"position": target["position"]}, StaffStatus.OPEN)
    if p is None:
        return _refuse("POSITION_NOT_FOUND")
    refusal = _mayor(actor_id, p.school) if p.kind == StaffKind.DIRECTOR.value else None if director_of(p.school_id) == actor_id else _refuse("NOT_DIRECTOR", school=p.school_id)
    if refusal is not None:
        return refusal
    if p.salary == target["salary_cents"]:
        return _refuse("NOTHING_CHANGES")
    if p.holder_id is None or target["salary_cents"] < p.salary:
        return None
    more = _potential(p.holder_id, target["salary_cents"]) - _potential(p.holder_id, p.salary)
    return spending_refusal(p.school_id, daily_cost(p.school_id) + more)


def set_salary(actor_id: int, target: Any) -> ActionResult:
    with transaction.atomic():
        p = StaffPosition.objects.filter(pk=target["position"]).first() if isinstance(target, dict) and _pos(target.get("position")) else None
        if p is not None:
            if p.holder_id:
                list(Player.objects.select_for_update().filter(pk=p.holder_id))
            list(School.objects.select_for_update().filter(pk=p.school_id))
        refusal = salary_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        now = game_clock.now()
        StaffSalaryChange.objects.create(position=p, old_cents=p.salary, new_cents=target["salary_cents"], by_id=actor_id, at=now)
        StaffPosition.objects.filter(pk=p.pk).update(salary=target["salary_cents"])
        return ActionResult(True, "OK", {"position": p.pk, "old_cents": p.salary, "salary_cents": target["salary_cents"]})


def buy_refusal(actor_id: int, target: Any, now=None) -> Optional[ActionResult]:
    """O Diretor compra Materiais escolares de quem os vende a empresas, com o orçamento da escola dele."""
    if not isinstance(target, dict) or set(target) != {"school", "offer", "quantity"} or not all(_pos(v) for v in target.values()):
        return _refuse("INVALID_PARAMS")
    s = _school(target["school"])
    if isinstance(s, ActionResult):
        return s
    if director_of(s.pk) != actor_id:
        return _refuse("NOT_DIRECTOR", school=s.pk)
    offer = Offer.objects.select_related("product").filter(pk=target["offer"], status="open", product__key=MATERIALS_PRODUCT).exclude(company__type="retail").first()
    if offer is None:
        return _refuse("OFFER_NOT_OPEN")
    owner = owner_of(offer.company_id)
    from politics.rules import mandate_of
    if owner is not None and (owner == actor_id or mandate_of(owner) is not None):                       # 06.23, e o próprio Diretor não compra de si mesmo
        return _refuse("CONFLICT_OF_INTEREST")
    if target["quantity"] > offer.remaining:
        return _refuse("QUANTITY_NOT_AVAILABLE", available=offer.remaining)
    free = materials.max_materials(s.stars) - s.materials
    if target["quantity"] > free:
        return _refuse("MATERIALS_FULL", free=free)
    total, treasury = target["quantity"] * offer.unit_price_cents, account_of(Level.MUNICIPALITY, s.neighborhood.city_id)
    refusal = spending_refusal(s.pk, total, now)
    if refusal is not None:
        return refusal
    available = ledger.available_of(treasury.pk)
    return None if available >= total else _refuse("INSUFFICIENT_FUNDS", required=total, available=available)


def buy_materials(actor_id: int, target: Any) -> ActionResult:
    try:
        with transaction.atomic():
            _lock(target)
            refusal = buy_refusal(actor_id, target)
            if refusal is not None:
                return refusal
            now, school = game_clock.now(), School.objects.select_related("neighborhood").get(pk=target["school"])
            treasury = account_of(Level.MUNICIPALITY, school.neighborhood.city_id)
            bought = offers.buy_for_government(treasury.pk, target["offer"], target["quantity"], destination=f"school:{school.pk}", category=Area.EDUCATION.value)
            key = bought.detail.get("ledger_key", "")
            stored = materials.credit_materials(school.pk, target["quantity"], key=f"{key}:school", reference_kind="market_offer", reference_id=target["offer"], origin="market", at=now) if bought.ok else bought
            if not stored.ok:
                raise offers._Undo(stored)
            SchoolPurchase.objects.create(school=school, quantity=target["quantity"], total_cents=bought.detail["total_cents"], ledger_key=key, bought_by_id=actor_id, competence_day=competence_day_of(now), at=now)
            return ActionResult(True, "OK", {"school": school.pk, "quantity": target["quantity"], "total_cents": bought.detail["total_cents"], "materials": stored.detail["materials"], **budget_view(school.pk, now)})
    except offers._Undo as undo:
        return undo.result


def dismiss_refusal(actor_id: int, target: Any, now=None) -> Optional[ActionResult]:
    """O Diretor dispensa professor e fecha vaga; o Prefeito dispensa o Diretor."""
    p = _position(target, StaffStatus.FILLED) or _position(target, StaffStatus.OPEN)
    if p is None:
        return _refuse("POSITION_NOT_FOUND")
    if p.kind == StaffKind.DIRECTOR.value:
        return _mayor(actor_id, p.school)
    return None if director_of(p.school_id) == actor_id else _refuse("NOT_DIRECTOR", school=p.school_id)


def dismiss_staff(actor_id: int, target: Any) -> ActionResult:
    with transaction.atomic():
        p = StaffPosition.objects.filter(pk=target["position"]).first() if isinstance(target, dict) and _pos(target.get("position")) else None
        if p is not None and p.holder_id:
            list(Player.objects.select_for_update().filter(pk=p.holder_id))
        refusal = dismiss_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        _close(p)
        return ActionResult(True, "OK", {"position": p.pk, "was": p.status})


def _close(p: StaffPosition) -> None:
    StaffPosition.objects.filter(pk=p.pk).update(status=StaffStatus.CLOSED.value, closed_at=game_clock.now())
    StaffApplication.objects.filter(position=p, pending=True).update(pending=False)


def resign_refusal(player_id: int) -> Optional[ActionResult]:
    return None if job_of(player_id) is not None else _refuse("NOT_SCHOOL_STAFF")


def resign(player_id: int) -> ActionResult:
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=player_id))
        p = job_of(player_id)
        if p is None:
            return _refuse("NOT_SCHOOL_STAFF")
        _close(p)
        return ActionResult(True, "OK", {"position": p.pk, "school": p.school_id})


# --- o Trabalho -------------------------------------------------------------------------------------------------------------------------------------------

def teacher_contribution(level: Decimal, specialization: Decimal, at: Optional[int] = None) -> Explained:
    """§11: valor base × DiminishingReturns(skill) × (1 + especialização × bônus). O retorno decrescente é `2·nível/(nível + K)`: vale 1 em K e nunca passa de 2."""
    return (Calc("base_per_work", params.TEACHER_BASE_PER_WORK).mul("diminishing_returns_skill", 2 * level / (level + params.TEACHER_SKILL_HALF))
            .mul("specialization", 1 + specialization * params.TEACHER_SPECIALIZATION_BONUS).result(at))


def bonus_of(school_id: int, day: int) -> Decimal:
    """Bônus dos professores que vale no dia `day`: a soma do que foi trabalhado na véspera (§12)."""
    return TeacherWork.objects.filter(school_id=school_id, competence_day=day - 1).aggregate(s=Sum("contribution"))["s"] or Decimal(0)


def _activity(player: Player, action: Action, now: int) -> Optional[ActivityContext]:
    p = job_of(player.pk) if action is Action.WORK else None
    return None if p is None else ActivityContext(skills=(SKILL.value,), specialization_key=SPECIALIZATION if p.kind == StaffKind.TEACHER.value else None)


def _exhausted(player: Player, action: Action, now: int, activity) -> Optional[str]:
    """Sem orçamento para o próximo salário, ninguém trabalha na escola: a conta para, em vez de virar dívida."""
    p = job_of(player.pk) if action is Action.WORK else None
    return None if p is None or spending_refusal(p.school_id, p.salary, now) is None else "SCHOOL_BUDGET_EXHAUSTED"


def _on_work(ctx: ActionHookContext) -> Optional[Dict[str, Any]]:
    p = job_of(ctx.player.pk) if ctx.action is Action.WORK else None
    if p is None:
        return None
    payroll.ensure_limits_provider()
    sequence = TeacherWork.objects.filter(player_id=ctx.player.pk).count() + 1
    key = f"school_wage:{ctx.player.pk}:{sequence}"
    treasury = account_of(Level.MUNICIPALITY, p.school.neighborhood.city_id)
    paid = remuneration.pay_remuneration_now(key=key, player_id=ctx.player.pk, payer_id=treasury.pk, nature=Nature.WAGE, due=p.salary, earned_at=ctx.now, policy=Policy.PENDING,
                                             reference_kind="school_wage", reference_id=f"{ctx.player.pk}:{sequence}", tax_rate=legal.income_tax_rate())
    if not paid.ok:
        raise RuntimeError(f"salário da escola recusado pelo registro monetário: {paid.code} {paid.detail}")
    teaching = p.kind == StaffKind.TEACHER.value
    gain = teacher_contribution(get_levels(ctx.player.pk)[SKILL], specialization_value(ctx.player.pk, SPECIALIZATION), ctx.now) if teaching else None
    TeacherWork.objects.create(player_id=ctx.player.pk, position=p, school=p.school, sequence=sequence, competence_day=competence_day_of(ctx.now), contribution=gain.value if teaching else 0,
                               due=p.salary, request_key=key, at=ctx.now, explained=gain.to_dict() if teaching else {})
    d = paid.detail
    return {"school": p.school_id, "kind": p.kind, "due": p.salary, "paid": d["paid"], "pending": d["pending"], "quality_tomorrow": gain}


def openings(limit: int = 200) -> List[Dict[str, Any]]:
    rows = StaffPosition.objects.select_related("school__neighborhood__city").filter(status=StaffStatus.OPEN.value).order_by("-salary", "pk")[:limit]
    return [{"position": p.pk, "school": p.school.name, "city": p.school.neighborhood.city.name, "salary": p.salary} for p in rows]


def register() -> None:
    register_activity_provider(PROVIDER, _activity)
    register_action_hook(PROVIDER, _on_work)
    register_block_provider(PROVIDER, _exhausted)
    payroll.register_wage_skill(PROVIDER, lambda player_id: SKILL if job_of(player_id) is not None else None)
    jobs.register_hire_guard(PROVIDER, lambda player_id: _refuse("SCHOOL_STAFF", player=player_id) if job_of(player_id) is not None else None)
    jobs.register_leave_hook(leave_for_office)


def leave_for_office(player_id: int, now: int) -> None:
    p = job_of(player_id)
    if p is not None:
        _close(p)
