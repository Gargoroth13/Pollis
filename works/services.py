"""
Obras públicas: Governo → projeto → orçamento reservado → contrato → construção → pagamento → conclusão (09 §15; 10 §18-20).

  abrir     quem ocupa o cargo executivo publica o imóvel, o lote público e o preço. O preço inteiro fica reservado na conta do governo; um compromisso novo passa pelo teto de déficit (24 §24.16)
            e, no Município com plano confirmado, pela dotação da área (09 §5).
  assumir   a primeira Construtora apta que aceitar o preço contrata e começa a obra na mesma hora. O governante não escolhe quem: a chamada é pública, a mesma para todos.
  concluir  o Trabalho que completa a obra ergue o prédio, paga a Construtora com a reserva (`PUBLIC_WORKS_PAYMENT`) e deixa o prédio com o governo, na mesma transação.
  desfazer  o governo cancela enquanto ninguém assumiu, ou depois do prazo; se a Construtora falir, a reserva volta ao governo e o lote fica livre.

Proteções: o preço tem teto objetivo (valor da construção pela avaliação de `properties.valuation` × (1 + margem)), que o governante não escolhe; e, se a Construtora for de quem abriu a obra ou
de quem ocupa o cargo, isso fica marcado e público. Empresa de quem ocupa QUALQUER cargo político não recebe contrato público (06.23); a marca cobre quem abriu a obra e já deixou o cargo.

Escolas e hospitais prontos ainda não têm efeito sobre vagas e saúde: essas ligações são de P1.06d e do sistema de saúde.
PROTOCOLO: jogador → empresa → obra → contas.
"""
from __future__ import annotations

from decimal import ROUND_CEILING, Decimal
from typing import Any, Dict, List, Optional

from django.db import transaction

from budget import debt, fiscal, plans
from budget.authority import authority_refusal, holder_of
from budget.constants import Area, Level
from budget.govs import account_of, parse_gov, refuse, state_of_city
from catalog.models import Product
from companies import construction, legal, params as company_params
from companies.constants import CompanyStatus, CompanyType
from companies.models import Company
from companies.services import company_account, owner_of
from core import clock as game_clock
from core.breakdown import Calc, Explained
from geography.models import Lot
from ledger import services as ledger
from ledger.constants import Nature
from ledger.money import competence_day_of
from ledger.services import HoldUse
from market import pricing
from players.models import Player
from players.services import ActionResult
from politics import rules as politics
from properties import params as property_params, services as properties
from properties.constants import BuildingFamily, OwnerKind
from properties.titles import owner_of_lot

from . import params
from .constants import WorkStatus
from .models import PublicWork

REFERENCE_KIND = "public_work"
CREATE_KEYS = frozenset({"government", "kind", "lot", "price_cents", "goal"})
AREA_OF_KIND = {"public_school": Area.EDUCATION, "public_hospital": Area.HEALTH, "public_office": Area.INFRASTRUCTURE}
ACTIVE = (WorkStatus.OPEN.value, WorkStatus.BUILDING.value)


def _pos(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value < 2 ** 63


def kinds() -> List[str]:
    return sorted(k for k, b in property_params.BUILDING_TYPES.items() if b.family is BuildingFamily.INSTITUTIONAL)


def materials_cost(kind: str) -> int:
    """Centavos: os materiais da obra inteira ao preço de referência do Mercado."""
    products = {p.key: p for p in Product.objects.filter(key__in=construction.bill_of(kind))}
    return int(sum(quantity * pricing.limits_of(products[key]).reference for key, quantity in construction.bill_of(kind).items() if key in products))


def price_ceiling(kind: str) -> Explained:
    """O máximo que o governo pode oferecer: os trabalhos que a obra exige, em dias de salário mínimo da lei em vigor, mais os materiais (10b) ao preço de referência, mais a margem limitada (10 §19)."""
    works = company_params.CONSTRUCTION_PROJECTS[kind].work_units
    calc = Calc("wage_days", Decimal(works) / property_params.VALUATION_WORKS_PER_WAGE_DAY).mul("minimum_wage_day", legal.minimum_wage())
    calc = calc.add("construction_materials_cost", materials_cost(kind)).mul("limited_margin", 1 + params.MARGIN)
    return calc.add("round_up", calc.value.to_integral_value(rounding=ROUND_CEILING) - calc.value).result()


def _in_territory(lot: Lot, level: Level, territory: int) -> bool:
    city = lot.neighborhood.city_id
    return level is Level.UNION or (territory == city if level is Level.MUNICIPALITY else territory == state_of_city(city))


# --- abrir ----------------------------------------------------------------------------------------------------------------------------

def create_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != CREATE_KEYS or not _pos(target["lot"]) or not _pos(target["price_cents"]) or not isinstance(target["goal"], str):
        return refuse("INVALID_PARAMS", expected=sorted(CREATE_KEYS))
    if not 3 <= len(target["goal"].strip()) <= 160:
        return refuse("INVALID_GOAL", min=3, max=160)
    gov = parse_gov(target["government"])
    if isinstance(gov, ActionResult):
        return gov
    level, territory = gov
    refusal = authority_refusal(actor_id, level, territory)
    if refusal is not None:
        return refusal
    refusal = debt.discretionary_refusal(level, territory)
    if refusal is not None:
        return refusal
    if target["kind"] not in kinds():
        return refuse("UNKNOWN_PROJECT", project=str(target["kind"])[:60], allowed=kinds())
    lot = Lot.objects.select_related("neighborhood").filter(pk=target["lot"]).first()
    if lot is None:
        return refuse("LOT_NOT_FOUND", lot=target["lot"])
    if owner_of_lot(lot.pk)[0] is not OwnerKind.GOVERNMENT or lot.government_seats.exists() or hasattr(lot, "barracks"):
        return refuse("LOT_NOT_AVAILABLE", lot=lot.pk)
    if not _in_territory(lot, level, territory):
        return refuse("LOT_OUTSIDE_TERRITORY", lot=lot.pk)
    if PublicWork.objects.filter(lot=lot, status__in=ACTIVE).exists():
        return refuse("LOT_RESERVED", lot=lot.pk)
    refusal = properties.public_lot_refusal(lot, target["kind"])
    if refusal is not None:
        return refusal
    ceiling = price_ceiling(target["kind"])
    if target["price_cents"] > int(ceiling.value):
        return refuse("PRICE_ABOVE_CEILING", ceiling=int(ceiling.value), explained=ceiling.to_dict())
    now = game_clock.now() if now is None else now
    account, price = account_of(level, territory), target["price_cents"]
    available = ledger.available_of(account.pk)
    if available < price:
        return refuse("INSUFFICIENT_FUNDS", required=price, available=available)
    area = AREA_OF_KIND[target["kind"]]
    if level is Level.MUNICIPALITY:
        room = plans.area_headroom(territory, area, now)
        if room is not None and room - _committed(territory, area) < price:                      # sem plano confirmado não há dotação a respeitar (None ≠ 0)
            return refuse("AREA_BUDGET_EXCEEDED", area=area.value, available=room - _committed(territory, area), required=price)
    deficit = fiscal.deficit_check(level, territory, [(competence_day_of(now), price)], now)
    return None if deficit.allowed else refuse("DEFICIT_CEILING", **deficit.to_dict())


def _committed(city: int, area: Area) -> int:
    return sum(PublicWork.objects.filter(level=Level.MUNICIPALITY.value, territory=city, area=area.value, status__in=ACTIVE).values_list("price_cents", flat=True))


def create_work(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=actor_id))
        if isinstance(target, dict) and _pos(target.get("lot")):
            list(Lot.objects.select_for_update().filter(pk=target["lot"]))
        refusal = create_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        level, territory = parse_gov(target["government"])
        now, ceiling = game_clock.now(), price_ceiling(target["kind"])
        work = PublicWork.objects.create(level=level.value, territory=territory, goal=target["goal"].strip(), area=AREA_OF_KIND[target["kind"]].value, kind=target["kind"], lot_id=target["lot"],
                                         price_cents=target["price_cents"], ceiling_cents=int(ceiling.value), explained={"ceiling": ceiling.to_dict()}, opened_by_id=actor_id, opened_at=now)
        held = ledger.hold(account_of(level, territory).pk, work.price_cents, key=f"{REFERENCE_KIND}:{work.pk}", reference_kind=REFERENCE_KIND, reference_id=work.pk, at=now)
        if not held.ok:                                       # outro gasto do governo chegou antes à conta
            transaction.set_rollback(True)
            return refuse(held.code, **held.detail)
        PublicWork.objects.filter(pk=work.pk).update(hold_id=held.detail["hold_id"])
        return ActionResult(True, "OK", {"work": work.pk, "reserved_cents": work.price_cents, "ceiling_cents": work.ceiling_cents})


# --- cancelar --------------------------------------------------------------------------------------------------------------------------

def cancel_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"work"} or not _pos(target["work"]):
        return refuse("INVALID_PARAMS")
    work = PublicWork.objects.filter(pk=target["work"], status__in=ACTIVE).first()
    if work is None:
        return refuse("WORK_NOT_ACTIVE")
    refusal = authority_refusal(actor_id, Level(work.level), work.territory)
    if refusal is not None:
        return refusal
    now = game_clock.now() if now is None else now
    if work.status == WorkStatus.BUILDING.value and now < work.deadline_at:
        return refuse("CONTRACT_IN_FORCE", deadline_at=work.deadline_at)
    return None


def cancel_work(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        work = _locked(target)
        refusal = cancel_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        if work.job_id is not None:
            construction.cancel_job(work.job_id)
            properties.cancel_site_of(work.job_id)
        return ActionResult(True, "OK", {"work": work.pk, "released_cents": _close(work, WorkStatus.CANCELLED, game_clock.now())})


def _locked(target: Any, *more_companies: int) -> Optional[PublicWork]:
    work = PublicWork.objects.filter(pk=target["work"]).first() if isinstance(target, dict) and _pos(target.get("work")) else None
    ids = {*more_companies, *([work.company_id] if work is not None and work.company_id else [])}
    list(Company.objects.select_for_update().filter(pk__in=sorted(ids)).order_by("pk"))
    return None if work is None else PublicWork.objects.select_for_update().get(pk=work.pk)


def _close(work: PublicWork, status: WorkStatus, now: int) -> int:
    released = ledger.release_hold(work.hold_id, at=now).detail["released"]
    PublicWork.objects.filter(pk=work.pk).update(status=status.value, closed_at=now)
    return released


# --- assumir ----------------------------------------------------------------------------------------------------------------------------------

def take_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"work", "company"} or not _pos(target["work"]) or not _pos(target["company"]):
        return refuse("INVALID_PARAMS")
    work = PublicWork.objects.filter(pk=target["work"], status=WorkStatus.OPEN.value).first()
    if work is None:
        return refuse("WORK_NOT_OPEN")
    company = Company.objects.filter(pk=target["company"], status=CompanyStatus.OPERATING.value).first()
    if company is None or owner_of(company.pk) != actor_id:
        return refuse("NOT_OWNER", company=target["company"])
    if politics.mandate_of(actor_id) is not None:
        return refuse("CONFLICT_OF_INTEREST", why="empresa de quem ocupa cargo político não recebe contrato público (06.23)")
    if company.type != CompanyType.CONSTRUCTION.value:
        return refuse("COMPANY_TYPE_CANNOT_BUILD", company_type=company.type)
    needed = company_params.CONSTRUCTION_PROJECTS[work.kind].min_stars
    if company.stars < needed:
        return refuse("STARS_TOO_LOW", required=needed, stars=company.stars)
    current = construction.active_job(company.pk)
    return None if current is None else refuse("CONSTRUCTION_ACTIVE", project=current.project, progress=str(current.progress))


def take_work(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=actor_id))
        company_id = target.get("company") if isinstance(target, dict) else None
        work = _locked(target, *([company_id] if _pos(company_id) else []))
        refusal = take_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        now = game_clock.now()
        rulers = {work.opened_by_id, holder_of(Level(work.level), work.territory)} - {None}
        PublicWork.objects.filter(pk=work.pk).update(company_id=company_id, contracted_at=now, deadline_at=now + params.DEADLINE_DAYS * 86_400, related_to_ruler=actor_id in rulers)
        started = construction.start_construction(actor_id, company_id, work.kind, work.lot_id)
        if not started.ok:
            transaction.set_rollback(True)
            return started
        PublicWork.objects.filter(pk=work.pk).update(status=WorkStatus.BUILDING.value, job_id=started.detail["job"])
        return ActionResult(True, "OK", {"work": work.pk, "company": company_id, "job": started.detail["job"], "price_cents": work.price_cents, "deadline_at": now + params.DEADLINE_DAYS * 86_400,
                                         "related_to_ruler": actor_id in rulers})


# --- ganchos -----------------------------------------------------------------------------------------------------------------------------------------

def awarded(company_id: int, project_key: str, lot_id: int) -> bool:
    """Imóveis pergunta: esta Construtora pode erguer este prédio neste lote do governo? Só com a obra pública contratada com ela."""
    return PublicWork.objects.filter(company_id=company_id, kind=project_key, lot_id=lot_id, status=WorkStatus.OPEN.value, contracted_at__isnull=False).exists()


def _completed(job) -> None:
    work = PublicWork.objects.select_for_update().filter(job_id=job.pk, status=WorkStatus.BUILDING.value).first()
    if work is None:
        return
    key = f"{REFERENCE_KIND}:{work.pk}:payment"
    government = account_of(Level(work.level), work.territory)
    paid = ledger.transfer(government.pk, company_account(work.company_id).pk, work.price_cents, Nature.PUBLIC_WORKS_PAYMENT, key=key, reference_kind=REFERENCE_KIND, reference_id=work.pk,
                           at=job.completed_at, category=work.area, operation="public_work", uses=(HoldUse(work.hold_id, work.price_cents),), explained={"work": work.pk, "kind": work.kind})
    if not paid.ok:                                              # o dinheiro está reservado desde a abertura: falhar aqui é defeito, e a conclusão inteira se desfaz
        raise RuntimeError(f"pagamento da obra pública {work.pk}: {paid.code} {paid.detail}")
    PublicWork.objects.filter(pk=work.pk).update(status=WorkStatus.COMPLETED.value, closed_at=job.completed_at, ledger_key=key)


def _builder_failed(company_id: int, now: int) -> None:
    for work in PublicWork.objects.select_for_update().filter(company_id=company_id, status=WorkStatus.BUILDING.value).order_by("pk"):
        _close(work, WorkStatus.FAILED, now)


def register() -> None:
    from insolvency import services as insolvency
    properties.register_public_builder(awarded)
    construction.register_completion_hook("works", _completed)
    insolvency.register_before_decree(_builder_failed)


# --- ler ---------------------------------------------------------------------------------------------------------------------------------------------------

def listing(status: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
    rows = PublicWork.objects.select_related("company", "lot__neighborhood__city").order_by("-id")
    if status is not None:
        rows = rows.filter(status=status)
    return [{"work": w.pk, "level": w.level, "territory": w.territory, "goal": w.goal, "area": w.area, "kind": w.kind, "name": company_params.CONSTRUCTION_PROJECTS[w.kind].name, "lot": w.lot_id,
             "city": w.lot.neighborhood.city.name, "price_cents": w.price_cents, "ceiling_cents": w.ceiling_cents, "status": w.status, "company": None if w.company is None else w.company.name,
             "related_to_ruler": w.related_to_ruler, "opened_at": w.opened_at, "deadline_at": w.deadline_at, "closed_at": w.closed_at,
             "min_stars": company_params.CONSTRUCTION_PROJECTS[w.kind].min_stars} for w in rows[:limit]]
