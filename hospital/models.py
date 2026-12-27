"""Internações e alimentação hospitalar (design/04 §14 e complemento D-20, 2026-12-24)."""
from django.db import models
from django.db.models import Q

WAITING, FED, NOT_NEEDED, UNSERVED = "waiting", "fed", "not_needed", "unserved"


class HospitalPolicy(models.Model):
    """Decisão do Prefeito sobre a comida do hospital (mandato de 2026-12-27, 3.1 e 3.4). Só se acrescenta: a última vale e o histórico é público."""

    city = models.ForeignKey("geography.City", on_delete=models.PROTECT, related_name="hospital_policies")
    copay_percent = models.PositiveSmallIntegerField()
    reserve_days = models.PositiveSmallIntegerField()
    decided_by = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [models.CheckConstraint(condition=Q(copay_percent__lte=50), name="hospitalpolicy_copay_max")]


class CityHealth(models.Model):
    """O benefício de QoL da saúde pública de uma cidade a partir de `at` (virada do dia), com a conta."""

    city = models.ForeignKey("geography.City", on_delete=models.PROTECT, related_name="health_days")
    at = models.BigIntegerField()
    bonus = models.DecimalField(max_digits=5, decimal_places=4)
    explained = models.JSONField(default=dict)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["city", "at"], name="cityhealth_one_per_day")]


class HospitalStay(models.Model):
    """Uma internação, vista pela primeira vez no processamento do jogador. Só a parte alimentar muda, e uma única vez, de `waiting` para um estado final."""

    player = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="hospital_stays")
    admitted_at = models.BigIntegerField()
    until = models.BigIntegerField()
    city = models.ForeignKey("geography.City", null=True, blank=True, on_delete=models.PROTECT, related_name="+")          # onde está internado: a cidade do hospital
    malnutrition = models.BooleanField()                                 # a penalidade de Nutrição supera a recuperação de base
    nutrition_at_admission = models.DecimalField(max_digits=12, decimal_places=6)
    feeding = models.CharField(max_length=12, default=WAITING, choices=[(s, s) for s in (WAITING, FED, NOT_NEEDED, UNSERVED)])
    reason = models.CharField(max_length=40, blank=True, default="")    # por que não foi servida (última recusa)
    fed_at = models.BigIntegerField(null=True, blank=True)
    product = models.ForeignKey("catalog.Product", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    units = models.PositiveIntegerField(default=0)
    cost_cents = models.PositiveBigIntegerField(default=0)
    patient_paid_cents = models.PositiveBigIntegerField(default=0)
    payer_account = models.ForeignKey("ledger.Account", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    ledger_key = models.CharField(max_length=120, blank=True, default="")          # compra no Varejo; vazio = saiu do estoque
    stock_key = models.CharField(max_length=160, blank=True, default="")             # movimento do estoque público que serviu a refeição
    explained = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["player", "until"], name="hospitalstay_unique_admission"),
                       models.CheckConstraint(condition=~Q(feeding=FED) | Q(units__gt=0, fed_at__isnull=False, product__isnull=False) & (~Q(ledger_key="") | ~Q(stock_key="")), name="hospitalstay_fed_has_source"),
                       models.CheckConstraint(condition=Q(patient_paid_cents__lte=models.F("cost_cents")), name="hospitalstay_share_within_cost")]
        indexes = [models.Index(fields=["feeding", "until"], name="hospitalstay_waiting")]
