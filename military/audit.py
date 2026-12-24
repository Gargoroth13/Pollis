"""
Auditoria do sistema militar (19.44; só lê). Invariantes:
  1  incompatibilidades do militar (19.1): sem emprego, sem empresa em operação e sem cargo político
  2  um titular por posto: Marechal no país, General no Estado, Capitão na cidade; toda patente vem de nomeações registradas
  3  milícia: o líder é membro; sem membros está dormente; o último evento de liderança é o líder atual
  4  soldo: cada pedido de `MILITARY_PAY` é da União, de um serviço que existia naquele dia, e um só por (serviço, dia)
"""
from __future__ import annotations

from collections import Counter

from companies.constants import CompanyStatus, PositionKind, PositionStatus
from companies.models import Position
from ledger import services as ledger
from ledger.constants import Nature
from ledger.models import RemunerationRequest
from politics import rules as politics
from politics.audit import AuditReport

from .constants import Rank
from .models import Membership, Militia, Soldier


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
    report.stats.update({"soldiers": Soldier.objects.filter(ended_at__isnull=True).count(), "militias": Militia.objects.count()})
    return report
