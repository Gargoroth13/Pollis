"""
Evolução da escola, pública ou particular (03 §13; mandato do GD de 2026-12-27, 4.9).

  EXIGE     qualidade média dos últimos 7 dias ≥ `QUALITY_SHARE` da qualidade que as estrelas de hoje permitem; dinheiro (o preço da obra, reservado na abertura); uma Construtora que aceite; e os
            materiais que a obra consome, como em toda obra.
  QUEM ABRE o Prefeito (escola pública, dinheiro do Município, área Educação, até o preço-teto das obras públicas) ou o Dono (particular, dinheiro da empresa, preço livre).
  CONCLUIU  a Construtora recebe e a escola ganha a estrela. Perder qualidade depois não tira estrela.
Obra pública de `public_school` concluída: nasce uma escola pública nova no bairro do prédio.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional

from django.db import transaction
from django.db.models import Avg, Count

from budget import debt, plans
from budget.authority import authority_refusal, holder_of
from budget.constants import Area, Level
from budget.govs import account_of
from companies import construction, delegation, params as company_params
from companies.constants import CompanyStatus, CompanyType
from companies.delegation import Permission
from companies.models import Company
from companies.services import company_account, owner_of
from core import clock as game_clock
from core.breakdown import Calc, Explained
from ledger import services as ledger
from ledger.constants import Nature
from ledger.money import competence_day_of
from ledger.services import HoldUse
from players.models import Player
from players.services import ActionResult

from . import materials, params, services
from .constants import MAX_STARS, SchoolKind
from .models import QualityDay, School, SchoolExpansion

REFERENCE_KIND = "school_expansion"
OPEN, BUILDING, COMPLETED, CANCELLED, FAILED = "open", "building", "completed", "cancelled", "failed"


def _refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


def _pos(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 < v < 2 ** 63


def project_key(to_stars: int) -> str:
    return f"school_expansion_{to_stars}"


def quality_needed(stars: int) -> Explained:
    return Calc("star_potential", materials.max_materials(stars) * params.QUALITY_PER_MATERIAL).mul("quality_share", params.QUALITY_SHARE).result()


def quality_average(school_id: int, now: int) -> Dict[str, Any]:
    day = competence_day_of(now)
    row = QualityDay.objects.filter(school_id=school_id, day__gt=day - params.QUALITY_DAYS, day__lte=day).aggregate(a=Avg("quality"), n=Count("pk"))
    return {"average": Decimal(row["a"] or 0), "days": row["n"]}


def _payer(school: School):
    return account_of(Level.MUNICIPALITY, school.neighborhood.city_id) if school.kind == SchoolKind.PUBLIC.value else company_account(school.company_id)


def open_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"school", "price_cents"} or not all(_pos(v) for v in target.values()):
        return _refuse("INVALID_PARAMS")
    s = School.objects.select_related("neighborhood").filter(pk=target["school"], closed_at=None).first()
    if s is None:
        return _refuse("SCHOOL_NOT_FOUND", school=target["school"])
    public, price = s.kind == SchoolKind.PUBLIC.value, target["price_cents"]
    city = s.neighborhood.city_id
    if public:
        denied = authority_refusal(actor_id, Level.MUNICIPALITY, city) or debt.discretionary_refusal(Level.MUNICIPALITY, city)
    else:
        denied = None if owner_of(s.company_id) == actor_id else _refuse("NOT_OWNER", company=s.company_id)              # decisão patrimonial: só o Dono
    if denied is not None:
        return denied
    if s.stars >= MAX_STARS:
        return _refuse("MAX_STARS", stars=s.stars)
    if SchoolExpansion.objects.filter(school=s, status__in=(OPEN, BUILDING)).exists():
        return _refuse("EXPANSION_RUNNING", school=s.pk)
    now = game_clock.now() if now is None else now
    needed, got = quality_needed(s.stars), quality_average(s.pk, now)
    if got["days"] < params.QUALITY_DAYS or got["average"] < needed.value:
        return _refuse("SCHOOL_QUALITY_TOO_LOW", required=int(needed.value), average=int(got["average"]), days=got["days"], explained=needed.to_dict())
    if public:
        from works.services import price_ceiling
        ceiling = price_ceiling(project_key(s.stars + 1))
        if price > int(ceiling.value):
            return _refuse("PRICE_ABOVE_CEILING", ceiling=int(ceiling.value), explained=ceiling.to_dict())
        room = plans.area_headroom(city, Area.EDUCATION, now)
        if room is not None and room < price:
            return _refuse("AREA_BUDGET_EXCEEDED", area=Area.EDUCATION.value, available=room, required=price)
    available = ledger.available_of(_payer(s).pk)
    return None if available >= price else _refuse("INSUFFICIENT_FUNDS", required=price, available=available)


def open_expansion(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=actor_id))
        if isinstance(target, dict) and _pos(target.get("school")):
            list(School.objects.select_for_update().filter(pk=target["school"]))
        refusal = open_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        s, now = School.objects.select_related("neighborhood").get(pk=target["school"]), game_clock.now()
        average = quality_average(s.pk, now)["average"]
        row = SchoolExpansion.objects.create(school=s, to_stars=s.stars + 1, price_cents=target["price_cents"], payer_account=_payer(s), status=OPEN, quality_average=average.quantize(Decimal("0.01")), opened_by_id=actor_id, opened_at=now)
        held = ledger.hold(row.payer_account_id, row.price_cents, key=f"{REFERENCE_KIND}:{row.pk}", reference_kind=REFERENCE_KIND, reference_id=row.pk, at=now)
        if not held.ok:
            transaction.set_rollback(True)
            return _refuse(held.code, **held.detail)
        SchoolExpansion.objects.filter(pk=row.pk).update(hold_id=held.detail["hold_id"])
        return ActionResult(True, "OK", {"expansion": row.pk, "to_stars": row.to_stars, "reserved_cents": row.price_cents})


def _locked(target: Any) -> Optional[SchoolExpansion]:
    pk = target.get("expansion") if isinstance(target, dict) else None
    row = SchoolExpansion.objects.filter(pk=pk).first() if _pos(pk) else None
    if row is not None:
        list(Company.objects.select_for_update().filter(pk__in=sorted({c for c in (target.get("company"), row.company_id) if _pos(c)})).order_by("pk"))
        list(School.objects.select_for_update().filter(pk=row.school_id))
        row = SchoolExpansion.objects.select_for_update().get(pk=row.pk)
    return row


def cancel_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    """Só antes de uma Construtora assumir, ou depois do prazo dela."""
    if not isinstance(target, dict) or set(target) != {"expansion"} or not _pos(target["expansion"]):
        return _refuse("INVALID_PARAMS")
    row = SchoolExpansion.objects.select_related("school__neighborhood").filter(pk=target["expansion"], status__in=(OPEN, BUILDING)).first()
    if row is None:
        return _refuse("WORK_NOT_ACTIVE")
    s = row.school
    denied = authority_refusal(actor_id, Level.MUNICIPALITY, s.neighborhood.city_id) if s.kind == SchoolKind.PUBLIC.value else None if owner_of(s.company_id) == actor_id else _refuse("NOT_OWNER", company=s.company_id)
    if denied is not None:
        return denied
    now = game_clock.now() if now is None else now
    return _refuse("CONTRACT_IN_FORCE", deadline_at=row.deadline_at) if row.status == BUILDING and now < row.deadline_at else None


def cancel(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        row = _locked(target)
        refusal = cancel_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        if row.job_id is not None:
            construction.cancel_job(row.job_id)
        return ActionResult(True, "OK", {"expansion": row.pk, "released_cents": _close(row, CANCELLED, game_clock.now())})


def _close(row: SchoolExpansion, status: str, now: int) -> int:
    released = ledger.release_hold(row.hold_id, at=now).detail["released"]
    SchoolExpansion.objects.filter(pk=row.pk).update(status=status, closed_at=now)
    return released


def take_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"expansion", "company"} or not all(_pos(v) for v in target.values()):
        return _refuse("INVALID_PARAMS")
    row = SchoolExpansion.objects.select_related("school").filter(pk=target["expansion"], status=OPEN).first()
    if row is None:
        return _refuse("WORK_NOT_OPEN")
    company = Company.objects.filter(pk=target["company"], status=CompanyStatus.OPERATING.value).first()
    denied = _refuse("NOT_OWNER", company=target["company"]) if company is None else delegation.refusal(actor_id, company.pk, Permission.PRODUCTION, Permission.SALES)
    if denied is not None:
        return denied
    from politics.rules import mandate_of
    if row.school.kind == SchoolKind.PUBLIC.value and mandate_of(owner_of(company.pk)) is not None:                    # 06.23
        return _refuse("CONFLICT_OF_INTEREST")
    if company.type != CompanyType.CONSTRUCTION.value:
        return _refuse("COMPANY_TYPE_CANNOT_BUILD", company_type=company.type)
    needed = company_params.CONSTRUCTION_PROJECTS[project_key(row.to_stars)].min_stars
    if company.stars < needed:
        return _refuse("STARS_TOO_LOW", required=needed, stars=company.stars)
    current = construction.active_job(company.pk)
    return None if current is None else _refuse("CONSTRUCTION_ACTIVE", project=current.project)


def take(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=actor_id))
        row = _locked(target)
        refusal = take_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        now, company = game_clock.now(), target["company"]
        started = construction.start_construction(actor_id, company, project_key(row.to_stars), contracted=True)
        if not started.ok:
            transaction.set_rollback(True)
            return started
        rulers = {row.opened_by_id, holder_of(Level.MUNICIPALITY, School.objects.values_list("neighborhood__city_id", flat=True).get(pk=row.school_id))} if row.payer_account.kind == "municipality" else set()
        SchoolExpansion.objects.filter(pk=row.pk).update(status=BUILDING, company_id=company, job_id=started.detail["job"], deadline_at=now + params.EXPANSION_DEADLINE_DAYS * 86_400, related_to_ruler=owner_of(company) in rulers - {None})
        return ActionResult(True, "OK", {"expansion": row.pk, "company": company, "job": started.detail["job"], "price_cents": row.price_cents, "deadline_at": now + params.EXPANSION_DEADLINE_DAYS * 86_400})


# --- ganchos --------------------------------------------------------------------------------------------------------------------------------------

def completed(job) -> None:
    row = SchoolExpansion.objects.select_for_update().filter(job_id=job.pk, status=BUILDING).first()
    if row is None:
        return _new_public_school(job)
    key, area = f"{REFERENCE_KIND}:{row.pk}:payment", {"category": Area.EDUCATION.value} if row.payer_account.kind == "municipality" else {}
    paid = ledger.transfer(row.payer_account_id, company_account(row.company_id).pk, row.price_cents, Nature.PUBLIC_WORKS_PAYMENT if area else Nature.SALE, key=key, reference_kind=REFERENCE_KIND, reference_id=row.pk,
                           at=job.completed_at, operation="school_expansion", uses=(HoldUse(row.hold_id, row.price_cents),), **area)
    if not paid.ok:                                                  # reservado desde a abertura: falhar aqui é defeito, e a conclusão se desfaz
        raise RuntimeError(f"pagamento da ampliação {row.pk}: {paid.code} {paid.detail}")
    SchoolExpansion.objects.filter(pk=row.pk).update(status=COMPLETED, closed_at=job.completed_at, ledger_key=key)
    School.objects.filter(pk=row.school_id).update(stars=row.to_stars)


def _new_public_school(job) -> None:
    """A obra pública de uma escola abre uma escola pública a mais no bairro (09 §14; 10 §18)."""
    if job.project != "public_school":
        return
    from works.models import PublicWork
    work = PublicWork.objects.select_related("lot__neighborhood").filter(job_id=job.pk).first()
    if work is None:
        return
    n = School.objects.filter(neighborhood_id=work.lot.neighborhood_id, kind=SchoolKind.PUBLIC.value).count() + 1
    made = services.create_school(neighborhood_id=work.lot.neighborhood_id, kind=SchoolKind.PUBLIC, name=f"Escola Pública {work.lot.neighborhood.name} {n}"[:80], now=job.completed_at)
    if not made.ok:
        raise RuntimeError(f"escola da obra {work.pk}: {made.code} {made.detail}")


def builder_failed(company_id: int, now: int) -> None:
    """A Construtora ou a própria escola faliu: a obra para e o dinheiro reservado volta."""
    for row in SchoolExpansion.objects.select_for_update().filter(company_id=company_id, status=BUILDING).order_by("pk"):
        _close(row, FAILED, now)
    for row in SchoolExpansion.objects.select_for_update().filter(school__company_id=company_id, status__in=(OPEN, BUILDING)).order_by("pk"):
        if row.job_id is not None:
            construction.cancel_job(row.job_id)
        _close(row, FAILED, now)


def listing(limit: int = 100) -> List[Dict[str, Any]]:
    return [{"expansion": r.pk, "school": r.school_id, "name": r.school.name, "kind": r.school.kind, "to_stars": r.to_stars, "price_cents": r.price_cents, "status": r.status, "company": r.company_id,
             "min_stars": company_params.CONSTRUCTION_PROJECTS[project_key(r.to_stars)].min_stars, "related_to_ruler": r.related_to_ruler}
            for r in SchoolExpansion.objects.select_related("school").order_by("-pk")[:limit]]


def audit(report) -> None:
    """8: estrela além das de nascença só com ampliação concluída e paga; ampliação aberta tem a reserva dela."""
    from ledger.models import Entry
    done = dict(SchoolExpansion.objects.filter(status=COMPLETED).order_by().values_list("school_id").annotate(n=Count("pk")))
    for s in School.objects.all():
        if s.stars != s.founded_stars + done.get(s.pk, 0):
            report.add(8, "SCHOOL_STARS_WITHOUT_EXPANSION", school=s.pk, stars=s.stars, expansions=done.get(s.pk, 0))
    for r in SchoolExpansion.objects.select_related("hold"):
        if r.status == COMPLETED and sum(Entry.objects.filter(transaction__key=r.ledger_key).values_list("amount", flat=True)) != r.price_cents:
            report.add(8, "EXPANSION_PAYMENT_MISMATCH", expansion=r.pk)
        if (r.status in (OPEN, BUILDING)) != (r.hold is not None and r.hold.status == "active"):
            report.add(8, "EXPANSION_HOLD_MISMATCH", expansion=r.pk, status=r.status)


def register() -> None:
    from insolvency import services as insolvency
    construction.register_completion_hook("schools", completed)
    insolvency.register_before_decree(builder_failed)
