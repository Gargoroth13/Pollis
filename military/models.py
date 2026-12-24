from django.db import models
from django.db.models import Q

from .constants import DischargeReason, LeaderChange, MembershipEnd, Rank, RequestStatus


def _choices(enum_cls):
    return [(m.value, m.value) for m in enum_cls]


class Barracks(models.Model):
    """Quartel (19.3): local institucional ligado a um lote. Nasce do cenário; não é alvo, nem se compra, vende ou constrói por jogador (19.3.1)."""

    lot = models.OneToOneField("geography.Lot", on_delete=models.PROTECT, related_name="barracks")
    city = models.ForeignKey("geography.City", on_delete=models.PROTECT, related_name="barracks")
    scenario = models.CharField(max_length=80)
    vacancies = models.PositiveIntegerField(default=0)            # 19.1.1: vagas abertas pelo Presidente
    created_at = models.BigIntegerField()


class Soldier(models.Model):
    """Um período de serviço no Exército. O jogador tem no máximo um aberto; os encerrados são histórico."""

    player = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="military_service")
    barracks = models.ForeignKey(Barracks, on_delete=models.PROTECT, related_name="soldiers")
    rank = models.CharField(max_length=10, choices=_choices(Rank), default=Rank.SOLDIER.value)
    enlisted_at = models.BigIntegerField()
    ended_at = models.BigIntegerField(null=True, blank=True)
    end_reason = models.CharField(max_length=20, choices=_choices(DischargeReason), blank=True, default="")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["player"], condition=Q(ended_at__isnull=True), name="soldier_one_open_service"),
                       models.UniqueConstraint(fields=["rank"], condition=Q(ended_at__isnull=True, rank="marshal"), name="soldier_one_marshal"),
                       models.CheckConstraint(condition=Q(ended_at__isnull=True, end_reason="") | (Q(ended_at__isnull=False) & ~Q(end_reason="")), name="soldier_end_has_reason")]


class RankChange(models.Model):
    """Histórico das nomeações (19.2, 19.44)."""

    soldier = models.ForeignKey(Soldier, on_delete=models.PROTECT, related_name="rank_changes")
    old = models.CharField(max_length=10, choices=_choices(Rank))
    new = models.CharField(max_length=10, choices=_choices(Rank))
    by = models.BigIntegerField()
    at = models.BigIntegerField()


class Militia(models.Model):
    """Organização persistente de jogadores (19.7). Sem membros fica DORMENTE (sem líder), nunca dissolvida."""

    name = models.CharField(max_length=80, unique=True)
    founder = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="militias_founded")
    leader = models.OneToOneField("players.Player", null=True, blank=True, on_delete=models.PROTECT, related_name="militia_led")
    successor = models.ForeignKey("players.Player", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    anonymous = models.BooleanField(default=False)                # 19.7.4: oculta a composição, não o número de membros
    founded_at = models.BigIntegerField()
    scenario = models.CharField(max_length=80, blank=True, default="")


class Membership(models.Model):
    militia = models.ForeignKey(Militia, on_delete=models.PROTECT, related_name="memberships")
    player = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="militia_memberships")
    joined_at = models.BigIntegerField()
    ended_at = models.BigIntegerField(null=True, blank=True)
    end_reason = models.CharField(max_length=10, choices=_choices(MembershipEnd), blank=True, default="")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["player"], condition=Q(ended_at__isnull=True), name="membership_one_open")]
        indexes = [models.Index(fields=["militia", "ended_at"], name="membership_active")]


class JoinRequest(models.Model):
    militia = models.ForeignKey(Militia, on_delete=models.PROTECT, related_name="requests")
    player = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="militia_requests")
    status = models.CharField(max_length=10, choices=_choices(RequestStatus), default=RequestStatus.PENDING.value)
    created_at = models.BigIntegerField()
    decided_at = models.BigIntegerField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["militia", "player"], condition=Q(status="pending"), name="joinrequest_one_pending")]


class LeadershipEvent(models.Model):
    """Histórico auditável da liderança e do sucessor designado (19.7.2, 19.37)."""

    militia = models.ForeignKey(Militia, on_delete=models.PROTECT, related_name="leadership")
    kind = models.CharField(max_length=14, choices=_choices(LeaderChange))
    old = models.BigIntegerField(null=True, blank=True)
    new = models.BigIntegerField(null=True, blank=True)
    at = models.BigIntegerField()
    detail = models.JSONField(default=dict, blank=True)
