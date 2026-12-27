"""
Arquitetos (mandato do GD de 2026-12-27, 4.5): obra de alto padrão (`params.ARCHITECT_PROJECTS`) só começa com um.

  FUNCIONÁRIO  quem ocupa o cargo de Arquiteto na Construtora assina todas as obras dela e trabalha nelas como os demais.
  AUTÔNOMO     a Construtora propõe um projeto e um valor a alguém com diploma de Arquitetura; aceito, o dinheiro fica reservado; quando a obra começa, o arquiteto recebe (com o imposto de renda retido) e aquela
               contratação está usada. Vale para uma obra só. Ter outro emprego não impede.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from django.db import transaction

from core import clock as game_clock
from ledger import services as ledger
from ledger.constants import Nature
from ledger.services import HoldUse
from players.models import Player
from players.services import ActionResult

from . import delegation, legal, params
from .constants import CompanyStatus, CompanyType, PositionKind, PositionStatus
from .delegation import Permission
from .models import ArchitectProject, Company, Position
from .services import company_account

OFFERED, ACCEPTED, DECLINED, CANCELLED, USED = "offered", "accepted", "declined", "cancelled", "used"
REFERENCE_KIND = "architect_project"


def _refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


def _pos(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 < v < 2 ** 63


def employed(company_id: int) -> bool:
    return Position.objects.filter(company_id=company_id, kind=PositionKind.ARCHITECT.value, status=PositionStatus.FILLED.value).exists()


def ready(company_id: int, project: str) -> Optional[ArchitectProject]:
    return ArchitectProject.objects.filter(company_id=company_id, project=project, status=ACCEPTED).order_by("pk").first()


def requirement_refusal(company_id: int, project: str) -> Optional[ActionResult]:
    if project not in params.ARCHITECT_PROJECTS or employed(company_id) or ready(company_id, project) is not None:
        return None
    return _refuse("ARCHITECT_REQUIRED", project=project)


def use(company_id: int, project: str, job_id: int, now: int) -> None:
    """A obra começou: o autônomo recebe. Com Arquiteto contratado, a contratação avulsa fica guardada."""
    if project not in params.ARCHITECT_PROJECTS or employed(company_id):
        return
    row = ready(company_id, project)
    paid = ledger.post_taxed_payment(company_account(company_id).pk, ledger.player_account(row.architect_id).pk, row.fee_cents, nature=Nature.PROFESSIONAL_FEE, tax_rate=legal.income_tax_rate(),
                                     tax_nature=Nature.TAX_INCOME, key=f"{REFERENCE_KIND}:{row.pk}", reference_kind=REFERENCE_KIND, reference_id=row.pk, at=now, operation="architect", uses=(HoldUse(row.hold_id, row.fee_cents),))
    if not paid.ok:
        raise RuntimeError(f"honorário do projeto {row.pk}: {paid.code} {paid.detail}")
    ArchitectProject.objects.filter(pk=row.pk).update(status=USED, job_id=job_id, closed_at=now)


# --- ações ------------------------------------------------------------------------------------------------------------------------------------

def offer_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"company", "player", "project", "fee_cents"} or not all(_pos(target[k]) for k in ("company", "player", "fee_cents")) or target["fee_cents"] > 10 ** 12:
        return _refuse("INVALID_PARAMS")
    if target["project"] not in params.ARCHITECT_PROJECTS:
        return _refuse("UNKNOWN_PROJECT", allowed=sorted(params.ARCHITECT_PROJECTS))
    company = Company.objects.filter(pk=target["company"], status=CompanyStatus.OPERATING.value).first()
    denied = _refuse("NOT_OWNER", company=target["company"]) if company is None else delegation.refusal(actor_id, company.pk, Permission.HIRE, cents=target["fee_cents"])
    if denied is not None:
        return denied
    if company.type != CompanyType.CONSTRUCTION.value:
        return _refuse("COMPANY_TYPE_CANNOT_BUILD", company_type=company.type)
    if not Player.objects.filter(pk=target["player"]).exists():
        return _refuse("PLAYER_NOT_FOUND", player=target["player"])
    unqualified = delegation.diploma_refusal(target["player"], PositionKind.ARCHITECT.value)
    if unqualified is not None:
        return unqualified
    if ArchitectProject.objects.filter(company=company, project=target["project"], architect_id=target["player"], status__in=(OFFERED, ACCEPTED)).exists():
        return _refuse("ALREADY_APPLIED")
    available = ledger.available_of(company_account(company.pk).pk)
    return None if available >= target["fee_cents"] else _refuse("INSUFFICIENT_FUNDS", required=target["fee_cents"], available=available)


def offer(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        if isinstance(target, dict) and _pos(target.get("company")):
            list(Company.objects.select_for_update().filter(pk=target["company"]))
        refused = offer_refusal(actor_id, target)
        if refused is not None:
            return refused
        row = ArchitectProject.objects.create(company_id=target["company"], architect_id=target["player"], project=target["project"], fee_cents=target["fee_cents"], status=OFFERED, offered_by=actor_id, offered_at=game_clock.now())
        delegation.record(actor_id, row.company_id, Permission.HIRE, "offer_architect_project", cents=row.fee_cents, reference=row.pk)
        return ActionResult(True, "OK", {"proposal": row.pk})


def _row(target: Any, *statuses: str) -> Optional[ArchitectProject]:
    pk = target.get("proposal") if isinstance(target, dict) and set(target) == {"proposal"} else None
    return ArchitectProject.objects.filter(pk=pk, status__in=statuses).first() if _pos(pk) else None


def accept_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    row = _row(target, OFFERED)
    if row is None or row.architect_id != actor_id:
        return _refuse("PROPOSAL_NOT_FOUND")
    if Company.objects.filter(pk=row.company_id, status=CompanyStatus.OPERATING.value).first() is None:
        return _refuse("COMPANY_NOT_OPERATING")
    available = ledger.available_of(company_account(row.company_id).pk)
    return None if available >= row.fee_cents else _refuse("COMPANY_WITHOUT_FUNDS", required=row.fee_cents)


def accept(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        row = _row(target, OFFERED)
        if row is not None:
            list(Company.objects.select_for_update().filter(pk=row.company_id))
        refused = accept_refusal(actor_id, target)
        if refused is not None:
            return refused
        now = game_clock.now()
        held = ledger.hold(company_account(row.company_id).pk, row.fee_cents, key=f"{REFERENCE_KIND}:{row.pk}:hold", reference_kind=REFERENCE_KIND, reference_id=row.pk, at=now)
        if not held.ok:
            return _refuse(held.code, **held.detail)
        ArchitectProject.objects.filter(pk=row.pk).update(status=ACCEPTED, accepted_at=now, hold_id=held.detail["hold_id"])
        return ActionResult(True, "OK", {"proposal": row.pk, "fee_cents": row.fee_cents})


def end_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    """O arquiteto recusa ou desiste; a Construtora retira. Só enquanto a obra não começou."""
    row = _row(target, OFFERED, ACCEPTED)
    if row is None:
        return _refuse("PROPOSAL_NOT_FOUND")
    return None if row.architect_id == actor_id else delegation.refusal(actor_id, row.company_id, Permission.HIRE)


def end(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        row = _row(target, OFFERED, ACCEPTED)
        if row is not None:
            list(Company.objects.select_for_update().filter(pk=row.company_id))
        refused = end_refusal(actor_id, target)
        if refused is not None:
            return refused
        _close(row, DECLINED if row.architect_id == actor_id else CANCELLED, game_clock.now())
        if row.architect_id != actor_id:
            delegation.record(actor_id, row.company_id, Permission.HIRE, "end_architect_project", reference=row.pk)
        return ActionResult(True, "OK", {"proposal": row.pk})


def _close(row: ArchitectProject, status: str, now: int) -> None:
    if row.hold_id is not None:
        ledger.release_hold(row.hold_id, at=now)
    ArchitectProject.objects.filter(pk=row.pk).update(status=status, closed_at=now)


def release_for_bankruptcy(company_id: int, now: int) -> None:
    for row in ArchitectProject.objects.select_for_update().filter(company_id=company_id, status__in=(OFFERED, ACCEPTED)).order_by("pk"):
        _close(row, CANCELLED, now)


def view(*, company_id: Optional[int] = None, architect_id: Optional[int] = None, limit: int = 50) -> List[Dict[str, Any]]:
    rows = ArchitectProject.objects.select_related("company").order_by("-pk")
    rows = rows.filter(company_id=company_id) if company_id is not None else rows.filter(architect_id=architect_id)
    return [{"proposal": r.pk, "company": r.company_id, "company_name": r.company.name, "architect": r.architect_id, "project": r.project, "project_name": params.CONSTRUCTION_PROJECTS[r.project].name, "fee_cents": r.fee_cents,
             "status": r.status} for r in rows[:limit]]


def audit(report) -> None:
    """17: projeto usado foi pago pelo valor combinado; aceito tem reserva; obra de alto padrão tem arquiteto (contratado naquele momento ou autônomo)."""
    from ledger.models import Entry
    for r in ArchitectProject.objects.select_related("hold"):
        paid = sum(Entry.objects.filter(transaction__key=f"{REFERENCE_KIND}:{r.pk}").values_list("amount", flat=True))
        if paid != (r.fee_cents if r.status == USED else 0):
            report.add(17, "ARCHITECT_FEE_MISMATCH", proposal=r.pk, status=r.status, paid=paid)
        if (r.status == ACCEPTED) != (r.hold is not None and r.hold.status == "active"):
            report.add(17, "ARCHITECT_HOLD_MISMATCH", proposal=r.pk, status=r.status)
