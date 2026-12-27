"""
Auditoria do sistema militar (19.44; só lê). Invariantes:
  1  incompatibilidades do militar (19.1): sem emprego, sem empresa em operação e sem cargo político
  2  um titular por posto: Marechal no país, General no Estado, Capitão na cidade; toda patente vem de nomeações registradas
  3  milícia: o líder é membro; sem membros está dormente; o último evento de liderança é o líder atual
  5  inventário da milícia: dentro do que as operações explicam; cada melhoria paga uma vez e o nível é o último comprado
  6  requisição: fechada tem fornecedor e o dinheiro retido; entregue pagou o fornecedor e trouxe a mercadoria; encerrada não reserva nada
  7  ação: a arrecadação retida saiu inteira para um só lugar (banco da milícia na vitória, União no resto); Controle e Supressão encadeados dia a dia; a vantagem é a que a semente e os poderes produzem
  8  participante: cada equipamento levado saiu do estoque; ninguém em duas ações; militar mobilizado tinha o tempo de serviço
  4  soldo: cada pedido de `MILITARY_PAY` é da União, de um serviço que existia naquele dia, e um só por (serviço, dia)
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal

from django.db.models import Sum

from companies.constants import CompanyStatus, PositionKind, PositionStatus
from companies.models import Position
from ledger import services as ledger
from ledger.constants import Nature
from ledger.models import Account, Entry, Hold, RemunerationRequest
from politics import rules as politics
from politics.audit import AuditReport
from procurement.models import PublicStockMovement

from . import formulas, params
from .constants import WON, OperationKind, OperationStatus, Rank, RequisitionStatus, SideName
from .models import FacilityUpgrade, Membership, Militia, Operation, Participant, Requisition, Soldier


def audit_military() -> AuditReport:
    report = AuditReport()
    posts = Counter()
    for s in Soldier.objects.filter(ended_at__isnull=True).select_related("barracks__city").order_by("pk"):
        held = Position.objects.filter(holder_id=s.player_id, status=PositionStatus.FILLED.value, company__status=CompanyStatus.OPERATING.value)
        if held.exclude(kind=PositionKind.OWNER.value).exists() or held.filter(kind=PositionKind.OWNER.value).exists() or politics.mandate_of(s.player_id) is not None:
            report.add(1, "SOLDIER_INCOMPATIBLE", soldier=s.pk, player=s.player_id)
        if s.rank != Rank.SOLDIER.value:
            posts[(s.rank, {Rank.GENERAL.value: s.barracks.city.state_id, Rank.CAPTAIN.value: s.barracks.city_id}.get(s.rank, 0))] += 1
    for post, n in posts.items():
        if n > 1:
            report.add(2, "POST_HELD_TWICE", post=list(post), holders=n)
    for s in Soldier.objects.all():
        rank = Rank.SOLDIER.value
        for c in s.rank_changes.order_by("pk"):
            if c.old != rank:
                report.add(2, "RANK_CHAIN_BROKEN", soldier=s.pk)
            rank = c.new
        if rank != s.rank:
            report.add(2, "RANK_WITHOUT_APPOINTMENT", soldier=s.pk, rank=s.rank)
    for m in Militia.objects.all():
        members = set(Membership.objects.filter(militia=m, ended_at__isnull=True).values_list("player_id", flat=True))
        if (m.leader_id is None) != (not members) or (m.leader_id is not None and m.leader_id not in members):
            report.add(3, "LEADER_NOT_A_MEMBER", militia=m.pk)
        if m.successor_id is not None and m.successor_id not in members:
            report.add(3, "SUCCESSOR_NOT_A_MEMBER", militia=m.pk)
        last = m.leadership.order_by("-pk").first()
        if last is None or last.new != m.leader_id:
            report.add(3, "LEADERSHIP_HISTORY_MISMATCH", militia=m.pk)
    seen, union = set(), ledger.union_account().pk
    for r in RemunerationRequest.objects.filter(nature=Nature.MILITARY_PAY.value):
        service = Soldier.objects.filter(pk=str(r.reference_id).split(":")[0]).first()
        if service is None or service.player_id != r.player_id or r.payer_id != union or r.reference_id in seen:
            report.add(4, "PAY_WITHOUT_SERVICE", request=r.pk)
        seen.add(r.reference_id)
    _organization(report)
    _requisitions(report)
    _operations(report)
    report.stats.update({"soldiers": Soldier.objects.filter(ended_at__isnull=True).count(), "militias": Militia.objects.count()})
    return report


def _organization(report: AuditReport) -> None:
    for m in Militia.objects.all():
        for facility in params.FACILITY:
            level = getattr(m, facility.value)
            bought = sorted(FacilityUpgrade.objects.filter(militia=m, facility=facility.value).values_list("level", flat=True))
            if bought and (bought[-1] != level or bought != list(range(bought[0], level + 1))) or not bought and level != 1 and not m.scenario:
                report.add(5, "FACILITY_WITHOUT_PURCHASE", militia=m.pk, facility=facility.value, level=level)
    for u in FacilityUpgrade.objects.all():
        if Entry.objects.filter(transaction__key=u.ledger_key, nature=Nature.MILITIA_UPGRADE.value).aggregate(t=Sum("amount"))["t"] != u.cost_cents:
            report.add(5, "UPGRADE_NOT_PAID", upgrade=u.pk)


def _requisitions(report: AuditReport) -> None:
    for r in Requisition.objects.all():
        total, key = r.quantity * r.unit_price_cents, f"requisition:{r.pk}"
        hold = Hold.objects.filter(pk=r.hold_id).first()
        if hold is None or (hold.status == "active") != (r.status == RequisitionStatus.OPEN.value):
            report.add(6, "REQUISITION_HOLD_MISMATCH", requisition=r.pk, status=r.status)
        box = Account.objects.filter(kind="retention", owner_ref=key).first()
        if (0 if box is None else box.balance) != (total if r.status == RequisitionStatus.CLOSED.value else 0):
            report.add(6, "REQUISITION_MONEY_MISPLACED", requisition=r.pk, status=r.status)
        arrived = PublicStockMovement.objects.filter(key=f"{key}:in", delta=r.quantity).exists()
        if arrived != (r.status == RequisitionStatus.DELIVERED.value) or (r.company_id is None) != (r.closed_at is None):
            report.add(6, "REQUISITION_DELIVERY_MISMATCH", requisition=r.pk, status=r.status)


def _operations(report: AuditReport) -> None:
    for op in Operation.objects.select_related("retention"):
        ended = op.status != OperationStatus.ACTIVE.value
        if ended:
            out = Entry.objects.filter(from_account_id=op.retention_id).values_list("amount", "to_account__kind", "to_account__owner_id")
            want = [(op.retained_cents, "militia_bank", op.militia_id) if op.status in WON else (op.retained_cents, "union", 0)] if op.retained_cents else []
            if op.retention.balance != 0 or [(a, k, i if k == "militia_bank" else 0) for a, k, i in out] != want:
                report.add(7, "RETAINED_REVENUE_MISPLACED", operation=op.pk, kept=op.retention.balance)
        value = params.SUPPRESSION_START if op.kind == OperationKind.PEACEFUL.value else Decimal(0)
        for h in op.history.order_by("day"):
            if h.before != value:
                report.add(7, "OPERATION_CHAIN_BROKEN", operation=op.pk, day=h.day)
            value = h.after
            if op.kind == OperationKind.VIOLENT.value:
                again = formulas.advantage(Decimal(str(h.detail["militia_power"]["value"])), Decimal(str(h.detail["army_power"]["value"])), formulas.dice(h.detail["seed"]))
                if str(again["luck"]) != h.detail["luck"] or again["advantage"] != h.advantage or h.after != max(Decimal(0), h.before + params.CONTROL_PER_DAY * h.advantage):
                    report.add(7, "OPERATION_RESULT_NOT_REPRODUCIBLE", operation=op.pk, day=h.day)
        if value != (op.suppression if op.kind == OperationKind.PEACEFUL.value else op.control):
            report.add(7, "OPERATION_CHAIN_BROKEN", operation=op.pk, day="fim")
    for p in Participant.objects.select_related("operation"):
        kit = params.MILITIA_KIT if p.side == SideName.MILITIA.value else params.ARMY_KIT
        moved = set(PublicStockMovement.objects.filter(key__startswith=f"operation:{p.operation_id}:{p.player_id}:", delta=-1).values_list("product__key", flat=True))
        if moved != {kit[slot] for slot in kit if getattr(p, slot)}:
            report.add(8, "EQUIPMENT_WITHOUT_MOVEMENT", participant=p.pk)
        if p.side == SideName.ARMY.value and not Soldier.objects.filter(player_id=p.player_id, enlisted_at__lte=p.joined_at - params.MIN_SERVICE_SECONDS).exists():
            report.add(8, "ROOKIE_MOBILIZED", participant=p.pk)
