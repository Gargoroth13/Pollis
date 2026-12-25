"""Projeto público de construção (09 §14): governo, objetivo, território, custo, duração, estado e contrato. Público e permanente."""
from django.db import models
from django.db.models import Q

from budget.constants import Area, Level

from .constants import WorkStatus


def _choices(enum_cls):
    return [(m.value, m.name) for m in enum_cls]


class PublicWork(models.Model):
    level = models.CharField(max_length=12, choices=_choices(Level))
    territory = models.BigIntegerField()                            # 0 = União
    goal = models.CharField(max_length=160)
    area = models.CharField(max_length=20, choices=_choices(Area))  # de qual área do orçamento sai (09 §12)
    kind = models.CharField(max_length=40)                          # o imóvel definido (companies.params.CONSTRUCTION_PROJECTS)
    lot = models.ForeignKey("geography.Lot", on_delete=models.PROTECT, related_name="public_works")
    price_cents = models.BigIntegerField()                          # conhecido antes da execução (09 §15)
    ceiling_cents = models.BigIntegerField()                        # o máximo admitido quando foi publicada
    explained = models.JSONField(default=dict, blank=True)          # como o teto foi calculado e o exame do déficit
    hold = models.ForeignKey("ledger.Hold", null=True, on_delete=models.PROTECT, related_name="+")      # orçamento reservado
    status = models.CharField(max_length=10, choices=_choices(WorkStatus), default=WorkStatus.OPEN.value)
    opened_by = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="public_works_opened")
    opened_at = models.BigIntegerField()
    company = models.ForeignKey("companies.Company", null=True, blank=True, on_delete=models.PROTECT, related_name="public_works")
    job_id = models.BigIntegerField(null=True, blank=True, unique=True)
    related_to_ruler = models.BooleanField(null=True)               # a Construtora era de quem abriu a obra ou de quem ocupava o cargo? (transparência)
    contracted_at = models.BigIntegerField(null=True, blank=True)
    deadline_at = models.BigIntegerField(null=True, blank=True)
    closed_at = models.BigIntegerField(null=True, blank=True)
    ledger_key = models.CharField(max_length=120, blank=True, default="")

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["lot"], condition=Q(status__in=("open", "building")), name="publicwork_one_active_per_lot"),
            models.CheckConstraint(condition=Q(price_cents__gt=0, price_cents__lte=models.F("ceiling_cents")), name="publicwork_price_within_ceiling"),
            models.CheckConstraint(condition=~Q(status__in=("building", "completed")) | Q(company__isnull=False, job_id__isnull=False, contracted_at__isnull=False), name="publicwork_contracted_has_builder"),
        ]
        indexes = [models.Index(fields=["status", "id"], name="publicwork_status")]
