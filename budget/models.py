from django.db import models
from django.db.models import Q

from .constants import Area, BondStatus, DecisionKind, Level, PlanStatus


def _choices(enum_cls):
    return [(m.value, m.value) for m in enum_cls]


class GovernmentDecision(models.Model):
    """
    Decisão política de um governo, REGISTRADA E PÚBLICA (09 §27, §34). Só se acrescenta: não há edição nem exclusão pelo serviço.
    `territory_id` é o id do Estado/Município (0 = União). `data` guarda os fatores da decisão (origem, destino, valor, Explained).
    """

    kind = models.CharField(max_length=20, choices=_choices(DecisionKind))
    level = models.CharField(max_length=16, choices=_choices(Level))
    territory_id = models.BigIntegerField(default=0)
    actor_id = models.BigIntegerField()
    at = models.BigIntegerField()
    competence_day = models.IntegerField()
    data = models.JSONField(default=dict)
    ledger_key = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["level", "territory_id", "id"])]


class BudgetPlan(models.Model):
    """Distribuição do orçamento MUNICIPAL entre as áreas num período de 30 dias (09 §5, §27). Rascunho até a confirmação, que confere os pisos."""

    city = models.ForeignKey("geography.City", on_delete=models.PROTECT, related_name="budget_plans")
    period = models.IntegerField()
    status = models.CharField(max_length=12, choices=_choices(PlanStatus), default=PlanStatus.DRAFT.value)
    created_at = models.BigIntegerField()
    confirmed_at = models.BigIntegerField(null=True, blank=True)
    confirmed_by_id = models.BigIntegerField(null=True, blank=True)
    confirmed_total = models.BigIntegerField(null=True, blank=True)       # soma das linhas na confirmação (a auditoria a confere)
    confirmation = models.JSONField(null=True, blank=True)                # fatores da confirmação: base, pisos, disponível (Explained)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["city", "period"], name="budgetplan_one_per_city_period"),
            models.CheckConstraint(condition=Q(status="draft") | (Q(confirmed_at__isnull=False) & Q(confirmed_total__isnull=False)),
                                   name="budgetplan_confirmed_has_facts"),
        ]


class BudgetPlanLine(models.Model):
    plan = models.ForeignKey(BudgetPlan, on_delete=models.CASCADE, related_name="lines")
    area = models.CharField(max_length=20, choices=_choices(Area))
    amount_cents = models.BigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["plan", "area"], name="budgetplanline_one_per_area"),
            models.CheckConstraint(condition=Q(amount_cents__gte=0), name="budgetplanline_amount_not_negative"),
        ]


class FiscalDefault(models.Model):
    """
    Um episódio de inadimplência de um governo (mandato 6.2 e 6.3). `manager`: quem governava quando começou; `contractors`: quem emitiu os títulos vencidos e quanto. Fica para
    sempre, atravessa os mandatos e só muda uma vez, ao terminar.
    """

    level = models.CharField(max_length=16, choices=_choices(Level))
    territory_id = models.BigIntegerField(default=0)
    started_at = models.BigIntegerField()
    detected_at = models.BigIntegerField()
    ended_at = models.BigIntegerField(null=True, blank=True)
    owed_cents = models.BigIntegerField()
    manager = models.ForeignKey("players.Player", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    contractors = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["level", "territory_id"], condition=Q(ended_at__isnull=True), name="fiscaldefault_one_running")]


class Bond(models.Model):
    """Título da dívida pública (09 §19-22; 24 §24.15). O dinheiro vem do comprador; o título é dado do Orçamento, os pagamentos são do registro monetário."""

    level = models.CharField(max_length=16, choices=_choices(Level))
    territory_id = models.BigIntegerField(default=0)
    decision = models.OneToOneField(GovernmentDecision, on_delete=models.PROTECT, related_name="bond")
    principal_cents = models.BigIntegerField()
    interest_rate = models.DecimalField(max_digits=9, decimal_places=6)          # total do período, fração do principal
    interest_cents = models.BigIntegerField()                                       # congelado na emissão
    term_days = models.PositiveIntegerField()
    status = models.CharField(max_length=10, choices=_choices(BondStatus), default=BondStatus.OFFERED.value)
    offered_at = models.BigIntegerField()
    holder = models.ForeignKey("players.Player", null=True, blank=True, on_delete=models.PROTECT, related_name="public_bonds")
    bought_at = models.BigIntegerField(null=True, blank=True)
    due_day = models.IntegerField(null=True, blank=True)
    closed_at = models.BigIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(principal_cents__gt=0, interest_cents__gte=0, term_days__gt=0), name="bond_values_valid"),
            models.CheckConstraint(condition=models.Q(status__in=("offered", "withdrawn"), holder__isnull=True, due_day__isnull=True)
                                   | models.Q(status__in=("active", "overdue", "redeemed"), holder__isnull=False, due_day__isnull=False), name="bond_sold_has_holder"),
        ]
        indexes = [models.Index(fields=["status", "due_day"], name="bond_due"), models.Index(fields=["level", "territory_id", "status"], name="bond_issuer")]
