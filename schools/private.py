"""
Escola particular (03 §6; P-09; mandato do GD de 2026-12-27, 4.3): uma EMPRESA do tipo `school`.

  Tudo o que é de empresa vem de `companies`: fundação, conta, cargos, salários, limites, inadimplência, falência, administradores. Aqui fica só o que é de escola.
  DONO = DIRETOR   funda quem tem Pedagogia ou Administração. A escola nasce no bairro onde ele está, com 1★.
  PROFESSOR        cargo da empresa, com diploma de Pedagogia; o Trabalhar dele rende o mesmo bônus de qualidade do dia seguinte que na escola pública (03 §10-12).
  MATERIAIS        a empresa compra Materiais escolares no Mercado ou por contrato, para o estoque dela, e leva à escola (`supply_private_school`).
  MENSALIDADE      por dia (03 §6.1). O Dono fixa; vale para as cobranças seguintes. O primeiro dia é pago na matrícula. Sem preço definido ninguém entra. Imposto de venda como em qualquer venda.
  NÃO PAGOU        é expulso na hora e vai para uma escola PÚBLICA com vaga; o progresso dele (skills, tempo de fase escolar) não muda. Ninguém fica devendo.
  FECHOU           a falência fecha a escola e leva todos do mesmo jeito. Quem quiser troca de escola depois, pela regra de sempre.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from django.db import transaction

from companies import delegation, jobs, legal, stock
from companies.constants import CompanyType, PositionKind, StockOperation
from companies.delegation import Permission
from companies.models import Company
from companies.services import company_account, owner_of
from core import clock as game_clock, ticks
from core.timeline import TickKind
from ledger import services as ledger
from ledger.constants import Nature
from ledger.money import competence_day_of
from legislation.laws import in_force_value
from players.actions import Action
from players.hooks import ActionHookContext, register_action_hook
from players.models import Player
from players.services import ActionResult
from skills.services import get_levels, specialization_value
from travel.models import PlayerLocation

from . import materials, params, services, staff
from .constants import MATERIALS_PRODUCT, EnrollmentEnd, MaterialOperation, SchoolKind
from .models import Enrollment, School, SchoolTuition, TeacherWork, TuitionPayment

PROVIDER, TICK_NAME = "schools_private", "schools_tuition"


def _refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


def _pos(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 < v < 2 ** 63


# --- fundação ----------------------------------------------------------------------------------------------------------------------------

def founding_guard(player_id: int) -> Optional[ActionResult]:
    from . import university
    accepted = params.DIPLOMAS_FOR_STAFF["director"]
    return None if university.diplomas_of(player_id) & accepted else _refuse("DIPLOMA_REQUIRED", player=player_id, accepted=sorted(accepted))


def founded(company: Company, now: int) -> None:
    hood = PlayerLocation.objects.values_list("lot__neighborhood_id", flat=True).get(player_id=company.founder_id)
    made = services.create_school(neighborhood_id=hood, kind=SchoolKind.PRIVATE, name=company.name, owner_id=company.founder_id, company_id=company.pk, now=now)
    if not made.ok:
        raise RuntimeError(f"escola da empresa {company.pk}: {made.code} {made.detail}")


def school_of(company_id: int) -> Optional[School]:
    return School.objects.filter(company_id=company_id, closed_at=None).first()


def _mine(actor_id: Any, school_id: Any, *permissions: Permission):
    """(escola, None) ou (None, recusa): escola particular aberta em que ele manda, como Dono ou Administrador."""
    s = School.objects.select_related("company").filter(pk=school_id, kind=SchoolKind.PRIVATE.value, closed_at=None).first() if _pos(school_id) else None
    if s is None:
        return None, _refuse("SCHOOL_NOT_FOUND", school=repr(school_id)[:40])
    denied = delegation.refusal(actor_id, s.company_id, *permissions)
    return (None, denied) if denied is not None else (s, None)


# --- mensalidade ----------------------------------------------------------------------------------------------------------------------------

def tuition_cap() -> Optional[int]:
    cap = in_force_value("private_tuition_cap", "cents", params.TUITION_CAP_CENTS)
    return None if cap is None else int(cap)


def tuition_of(school_id: int) -> Optional[int]:
    """A mensalidade diária de hoje, já dentro do teto da lei; None = o Dono não definiu, e a escola não recebe alunos."""
    chosen = SchoolTuition.objects.filter(school_id=school_id).order_by("-pk").values_list("daily_cents", flat=True).first()
    cap = tuition_cap()
    return chosen if chosen is None or cap is None else min(chosen, cap)


def tuition_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"school", "daily_cents"} or not isinstance(target["daily_cents"], int) or isinstance(target["daily_cents"], bool) or not 0 < target["daily_cents"] <= 10 ** 9:
        return _refuse("INVALID_PARAMS")
    s, denied = _mine(actor_id, target["school"], Permission.SALES)
    if denied is not None:
        return denied
    cap = tuition_cap()
    if cap is not None and target["daily_cents"] > cap:
        return _refuse("TUITION_ABOVE_LAW", highest=cap)
    return _refuse("NOTHING_CHANGES") if tuition_of(s.pk) == target["daily_cents"] else None


def set_tuition(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        refusal = tuition_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        s = School.objects.get(pk=target["school"])
        SchoolTuition.objects.create(school=s, daily_cents=target["daily_cents"], set_by_id=actor_id, at=game_clock.now())
        delegation.record(actor_id, s.company_id, Permission.SALES, "set_school_tuition", reference=s.pk)
        return ActionResult(True, "OK", dict(target))


def entry_refusal(player_id: int, school: School) -> Optional[ActionResult]:
    """O que a escola particular exige de quem quer entrar, além das regras de toda troca de escola."""
    if school.closed_at is not None:
        return _refuse("SCHOOL_CLOSED", school=school.pk)
    price = tuition_of(school.pk)
    if price is None:
        return _refuse("TUITION_NOT_SET", school=school.pk)
    available = ledger.available_of(ledger.player_account(player_id).pk)
    return None if available >= price else _refuse("INSUFFICIENT_FUNDS", required=price, available=available)


def charge(player_id: int, school: School, day: int, at: int) -> bool:
    """Cobra UM dia. False = não alcança (nada é cobrado pela metade). Idempotente por aluno, escola e dia."""
    if TuitionPayment.objects.filter(player_id=player_id, school=school, competence_day=day).exists():
        return True
    price = tuition_of(school.pk)
    if price is None:
        return True
    payer = ledger.player_account(player_id).pk
    if ledger.available_of(payer) < price:
        return False
    key = f"tuition:{school.pk}:{player_id}:{day}"
    paid = ledger.post_taxed_payment(payer, company_account(school.company_id).pk, price, nature=Nature.TUITION, tax_rate=legal.sales_tax_rate(), territory=legal.tax_city(school.company_id), key=key, reference_kind="tuition", reference_id=f"{school.pk}:{day}",
                                     at=at, operation="private_school")
    if not paid.ok:
        return False
    TuitionPayment.objects.create(player_id=player_id, school=school, competence_day=day, amount_cents=price, ledger_key=key, at=at)
    return True


def daily_tuition(at: int) -> Dict[str, int]:
    """Na virada do dia, a mensalidade de quem está matriculado; quem não alcança vai para a pública."""
    day, charged, expelled = competence_day_of(at), 0, 0
    for school in School.objects.filter(kind=SchoolKind.PRIVATE.value, closed_at=None, company__isnull=False).order_by("pk"):
        for player_id in list(Enrollment.objects.filter(school=school, ended_at=None, started_at__lt=at).order_by("player_id").values_list("player_id", flat=True)):
            with transaction.atomic():
                list(Player.objects.select_for_update().filter(pk=player_id))
                if not Enrollment.objects.filter(school=school, player_id=player_id, ended_at=None).exists():
                    continue
                if charge(player_id, school, day, at):
                    charged += 1
                else:
                    move_to_public(player_id, school, EnrollmentEnd.EXPELLED, at)
                    expelled += 1
    return {"charged": charged, "expelled": expelled}


# --- transferência automática -----------------------------------------------------------------------------------------------------------------

def public_with_seat(neighborhood) -> School:
    """Uma pública com vaga: no bairro, depois na cidade, no estado e no país. Se todas estiverem cheias, a de origem do bairro: aluno nenhum fica sem escola."""
    rows = School.objects.filter(kind=SchoolKind.PUBLIC.value, closed_at=None).order_by("pk")
    city = neighborhood.city
    for near in (rows.filter(neighborhood=neighborhood), rows.filter(neighborhood__city=city), rows.filter(neighborhood__city__state_id=city.state_id), rows):
        for s in near:
            seats = services.seat_count(s)
            if seats is not None and services.enrolled_count(s.pk) < seats:
                return s
    return services.ensure_public_school(neighborhood.pk)


def move_to_public(player_id: int, school: School, reason: EnrollmentEnd, at: int) -> int:
    target = public_with_seat(school.neighborhood)
    Enrollment.objects.filter(player_id=player_id, ended_at=None).update(ended_at=at, end_reason=reason.value)
    Enrollment.objects.create(player_id=player_id, school=target, started_at=at)
    return target.pk


def close(company_id: int, now: int) -> None:
    """Falência decretada (`insolvency`): fecha a escola e transfere todos."""
    school = School.objects.select_for_update().filter(company_id=company_id, closed_at=None).first()
    if school is None:
        return
    for player_id in list(Enrollment.objects.filter(school=school, ended_at=None).order_by("player_id").values_list("player_id", flat=True)):
        move_to_public(player_id, school, EnrollmentEnd.CLOSED, now)
    School.objects.filter(pk=school.pk).update(closed_at=now)


# --- materiais ----------------------------------------------------------------------------------------------------------------------------------

def supply_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"school", "quantity"} or not _pos(target["quantity"]):
        return _refuse("INVALID_PARAMS")
    s, denied = _mine(actor_id, target["school"], Permission.STOCK)
    if denied is not None:
        return denied
    have = stock.quantity_of(s.company_id, MATERIALS_PRODUCT)
    if have < target["quantity"]:
        return _refuse("INSUFFICIENT_STOCK", available=have, required=target["quantity"])
    free = materials.max_materials(s.stars) - s.materials
    return None if target["quantity"] <= free else _refuse("MATERIALS_FULL", free=free)


def supply(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        s = School.objects.filter(pk=target["school"]).first() if isinstance(target, dict) and _pos(target.get("school")) else None
        if s is not None and s.company_id is not None:
            list(Company.objects.select_for_update().filter(pk=s.company_id))
            list(School.objects.select_for_update().filter(pk=s.pk))
        refusal = supply_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        now = game_clock.now()
        key = f"private_supply:{s.pk}:{s.material_movements.filter(operation=MaterialOperation.PURCHASE.value).count() + 1}"
        out = stock.debit_stock(s.company_id, MATERIALS_PRODUCT, target["quantity"], operation=StockOperation.SCHOOL_USE, destination=f"school:{s.pk}", key=key, reference_kind="school", reference_id=s.pk, at=now)
        inc = materials.credit_materials(s.pk, target["quantity"], key=key, reference_kind="company_stock", reference_id=s.company_id, origin=f"company:{s.company_id}", at=now) if out.ok else out
        if not inc.ok:
            transaction.set_rollback(True)
            return inc
        delegation.record(actor_id, s.company_id, Permission.STOCK, "supply_private_school", reference=s.pk)
        return ActionResult(True, "OK", {"school": s.pk, "quantity": target["quantity"], "materials": inc.detail["materials"]})


# --- professor da particular ------------------------------------------------------------------------------------------------------------------------

def _on_work(ctx: ActionHookContext) -> Optional[Dict[str, Any]]:
    job = jobs.current_job(ctx.player.pk) if ctx.action is Action.WORK else None
    if job is None or job.kind != PositionKind.TEACHER.value or job.company.type != CompanyType.SCHOOL.value:
        return None
    school = school_of(job.company_id)
    if school is None:
        return None
    gain = staff.teacher_contribution(get_levels(ctx.player.pk)[staff.SKILL], specialization_value(ctx.player.pk, staff.SPECIALIZATION), ctx.now)
    sequence = TeacherWork.objects.filter(player_id=ctx.player.pk).count() + 1
    TeacherWork.objects.create(player_id=ctx.player.pk, position=None, school=school, sequence=sequence, competence_day=competence_day_of(ctx.now), contribution=gain.value, due=0,
                               request_key=f"private_teacher:{ctx.player.pk}:{sequence}", at=ctx.now, explained=gain.to_dict())
    return {"school": school.pk, "quality_tomorrow": gain}


def listing(limit: int = 100) -> List[Dict[str, Any]]:
    return [{"school": s.pk, "name": s.name, "company": s.company_id, "owner": owner_of(s.company_id), "neighborhood": s.neighborhood.name, "neighborhood_id": s.neighborhood_id, "city": s.neighborhood.city.name, "stars": s.stars,
             "tuition_cents": tuition_of(s.pk), "students": services.enrolled_count(s.pk)}
            for s in School.objects.select_related("neighborhood__city").filter(kind=SchoolKind.PRIVATE.value, closed_at=None, company__isnull=False).order_by("pk")[:limit]]


def audit(report) -> None:
    """7: cada mensalidade tem o pagamento dela; ninguém está matriculado numa escola fechada; a escola particular aberta é de uma empresa em operação."""
    from ledger.models import Entry
    for p in TuitionPayment.objects.iterator():
        paid = sum(Entry.objects.filter(transaction__key=p.ledger_key).values_list("amount", flat=True))
        if paid != p.amount_cents:
            report.add(7, "TUITION_MISMATCH", payment=p.pk, expected=p.amount_cents, paid=paid)
    for e in Enrollment.objects.filter(ended_at=None, school__closed_at__isnull=False):
        report.add(7, "STUDENT_IN_CLOSED_SCHOOL", enrollment=e.pk)
    for s in School.objects.select_related("company").filter(kind=SchoolKind.PRIVATE.value, closed_at=None, company__isnull=False).exclude(company__status="operating"):
        report.add(7, "PRIVATE_SCHOOL_OF_DEAD_COMPANY", school=s.pk)


def register() -> None:
    from companies import services as companies
    from insolvency import services as insolvency
    companies.register_founding(CompanyType.SCHOOL, founding_guard, founded)
    insolvency.register_before_decree(close)
    register_action_hook(PROVIDER, _on_work)
    ticks.register(ticks.WORLD, TickKind.DAILY, TICK_NAME, priority=59)(lambda tick, ctx: daily_tuition(tick.at))


