"""Estoque público institucional: o do Exército (19 §19.6, sem limite de capacidade) e o dos Municípios. Só entra o que uma empresa entregou ou o cenário dotou; nada nasce sem origem."""
from django.db import models
from django.db.models import Q

from companies.models import _Immutable

from .constants import PublicStockOperation


class PublicStock(models.Model):
    account = models.ForeignKey("ledger.Account", on_delete=models.PROTECT, related_name="public_stock")       # a conta do governo é a identidade dele
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="+")
    quantity = models.BigIntegerField(default=0)                                                             # cache da soma dos movimentos
    value_cents = models.BigIntegerField(default=0)                                                          # quanto custou o que está guardado (custo médio)
    quality = models.DecimalField(max_digits=14, decimal_places=6, null=True, blank=True)                    # média ponderada do que entrou; None = produto sem qualidade

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["account", "product"], name="publicstock_once"), models.CheckConstraint(condition=Q(quantity__gte=0), name="publicstock_non_negative")]


class PublicStockMovement(_Immutable):
    account = models.ForeignKey("ledger.Account", on_delete=models.PROTECT, related_name="+")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="+")
    delta = models.BigIntegerField()
    quantity_after = models.BigIntegerField()
    value_cents = models.BigIntegerField(default=0)                                                          # custo que entrou (+) ou saiu (−) com estas unidades
    operation = models.CharField(max_length=12, choices=[(o.value, o.name) for o in PublicStockOperation])
    key = models.CharField(max_length=160, unique=True)
    reference_kind = models.CharField(max_length=40)
    reference_id = models.CharField(max_length=60)
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [models.CheckConstraint(condition=~Q(delta=0), name="publicstockmovement_not_zero")]
