from django.db import models
from django.db.models import Q

from .constants import DischargeReason, LeaderChange, MembershipEnd, OperationKind, OperationStatus, ParticipantStatus, Rank, RequestStatus, RequisitionStatus, SideName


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
    hq = models.PositiveSmallIntegerField(default=1)              # 19.8: Sede, Arsenal e Logística, de 1 a 5
    arsenal = models.PositiveSmallIntegerField(default=1)
    logistics = models.PositiveSmallIntegerField(default=1)
    resting_until = models.BigIntegerField(null=True, blank=True)          # descanso depois de uma ação (19.34)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(hq__range=(1, 5), arsenal__range=(1, 5), logistics__range=(1, 5)), name="militia_facilities_1_to_5")]


class Membership(models.Model):
    militia = models.ForeignKey(Militia, on_delete=models.PROTECT, related_name="memberships")
    player = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="militia_memberships")
    joined_at = models.BigIntegerField()
    ended_at = models.BigIntegerField(null=True, blank=True)
    end_reason = models.CharField(max_length=10, choices=_choices(MembershipEnd), blank=True, default="")
    making = models.CharField(max_length=40, blank=True, default="")                     # produto em que a fração abaixo foi acumulada (19.10)
    carry = models.DecimalField(max_digits=12, decimal_places=6, default=0)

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


class _Immutable(models.Model):
    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError(f"{type(self).__name__} é histórico: não se altera")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError(f"{type(self).__name__} é histórico: não se apaga")


class FacilityUpgrade(_Immutable):
    """19.8: cada melhoria comprada pela milícia, com o pagamento no razão."""

    militia = models.ForeignKey(Militia, on_delete=models.PROTECT, related_name="upgrades")
    facility = models.CharField(max_length=10)
    level = models.PositiveSmallIntegerField()
    cost_cents = models.BigIntegerField()
    ledger_key = models.CharField(max_length=120)
    at = models.BigIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["militia", "facility", "level"], name="facilityupgrade_once")]


class Requisition(models.Model):
    """Requisição Especial (19.11, Fluxo A): pedido anônimo da milícia. O dinheiro fica reservado no banco, passa à retenção no fechamento e só chega ao fornecedor na entrega."""

    militia = models.ForeignKey(Militia, on_delete=models.PROTECT, related_name="requisitions")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="+")
    quantity = models.PositiveIntegerField()
    unit_price_cents = models.BigIntegerField()
    status = models.CharField(max_length=10, choices=_choices(RequisitionStatus), default=RequisitionStatus.OPEN.value)
    created_at = models.BigIntegerField()
    expires_at = models.BigIntegerField()
    hold_id = models.BigIntegerField(null=True, blank=True)
    company = models.ForeignKey("companies.Company", null=True, blank=True, on_delete=models.PROTECT, related_name="militia_requisitions")          # nunca mostrado à milícia
    closed_at = models.BigIntegerField(null=True, blank=True)
    delivers_at = models.BigIntegerField(null=True, blank=True)
    ended_at = models.BigIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["status", "expires_at"], name="requisition_status")]


class ArmyState(models.Model):
    """Estado institucional do Exército (19.4) e a última QoL nacional medida (19.42). Uma linha só (pk=1)."""

    readiness = models.DecimalField(max_digits=5, decimal_places=4, default=1)
    readiness_day = models.IntegerField(null=True, blank=True)
    national_qol = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    qol_at = models.BigIntegerField(null=True, blank=True)


class Operation(models.Model):
    """Uma ação de milícia (19.15). O objetivo e o prazo são congelados na declaração; a arrecadação da cidade vai para a retenção enquanto ela durar (19.16)."""

    militia = models.ForeignKey(Militia, on_delete=models.PROTECT, related_name="operations")
    leader = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")            # quem declarou
    kind = models.CharField(max_length=10, choices=_choices(OperationKind))
    city = models.ForeignKey("geography.City", on_delete=models.PROTECT, related_name="operations")
    seat = models.BooleanField(default=False)                                                            # alvo: a Sede do Governo na capital nacional (19.35)
    lot = models.ForeignKey("geography.Lot", on_delete=models.PROTECT, related_name="+")                     # onde é preciso estar
    status = models.CharField(max_length=18, choices=_choices(OperationStatus), default=OperationStatus.ACTIVE.value)
    declared_at = models.BigIntegerField()
    days = models.PositiveSmallIntegerField()
    revenue_cents = models.BigIntegerField()                                                                 # arrecadação de 30 dias da cidade na declaração
    target = models.DecimalField(max_digits=10, decimal_places=2)
    control = models.DecimalField(max_digits=12, decimal_places=6, default=0)
    suppression = models.DecimalField(max_digits=12, decimal_places=6, default=0)
    retention = models.ForeignKey("ledger.Account", on_delete=models.PROTECT, related_name="+")
    president_mandate = models.BigIntegerField(null=True, blank=True)
    ended_at = models.BigIntegerField(null=True, blank=True)
    retained_cents = models.BigIntegerField(null=True, blank=True)                                          # quanto a retenção tinha no fim, e para quem foi (o banco da milícia ou a União)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["militia"], condition=Q(status="active"), name="operation_one_per_militia"),
                       models.UniqueConstraint(fields=["city"], condition=Q(status="active"), name="operation_one_per_city"),
                       models.CheckConstraint(condition=Q(status="active", ended_at__isnull=True) | (~Q(status="active") & Q(ended_at__isnull=False)), name="operation_end_matches_status")]


class Participant(models.Model):
    """Quem se comprometeu com a ação e o que levou. O equipamento sai do estoque ao se comprometer e nunca volta (19.29)."""

    operation = models.ForeignKey(Operation, on_delete=models.PROTECT, related_name="participants")
    player = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="operations")
    side = models.CharField(max_length=8, choices=_choices(SideName))
    status = models.CharField(max_length=10, choices=_choices(ParticipantStatus), default=ParticipantStatus.ACTIVE.value)
    joined_at = models.BigIntegerField()
    ended_at = models.BigIntegerField(null=True, blank=True)
    weapon = models.BooleanField(default=False)
    armor = models.BooleanField(default=False)
    kit = models.BooleanField(default=False)
    kit_used_on = models.PositiveSmallIntegerField(null=True, blank=True)                                  # dia da ação em que o kit foi gasto (19.26)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["operation", "player"], name="participant_once"),
                       models.UniqueConstraint(fields=["player"], condition=Q(status="active"), name="participant_one_action")]          # 19.33
        indexes = [models.Index(fields=["operation", "status"], name="participant_active")]


class Reinforcement(_Immutable):
    """19.2: o Capitão pede ao General; o General, ao Marechal."""

    operation = models.ForeignKey(Operation, on_delete=models.PROTECT, related_name="reinforcements")
    to_rank = models.CharField(max_length=10, choices=_choices(Rank))
    by = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")
    at = models.BigIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["operation", "to_rank"], name="reinforcement_once")]


class OperationDay(_Immutable):
    """A virada de um dia da ação (19.23), com a conta inteira: presentes, poderes, sorte, vantagem, Controle ou Supressão, feridos e kits. A auditoria refaz a partir daqui."""

    operation = models.ForeignKey(Operation, on_delete=models.PROTECT, related_name="history")
    day = models.PositiveSmallIntegerField()
    at = models.BigIntegerField()
    militia = models.PositiveIntegerField()
    army = models.PositiveIntegerField()
    advantage = models.DecimalField(max_digits=8, decimal_places=6)
    before = models.DecimalField(max_digits=12, decimal_places=6)
    after = models.DecimalField(max_digits=12, decimal_places=6)
    detail = models.JSONField(default=dict)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["operation", "day"], name="operationday_once")]
