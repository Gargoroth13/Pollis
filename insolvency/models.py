"""Falência, leilões da liquidação e estoque da União (design/25 §25.5-25.7). Histórico público e permanente: nada é apagado."""
from django.db import models
from django.db.models import Q

from .constants import AssetKind, BankruptcyStatus, LotStatus


def _choices(enum_cls):
    return [(m.value, m.name) for m in enum_cls]


class InsolvencyImmutableError(Exception):
    code = "INSOLVENCY_IMMUTABLE"


class _Immutable(models.Model):
    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise InsolvencyImmutableError(f"{type(self).__name__} é imutável")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise InsolvencyImmutableError(f"{type(self).__name__} é imutável")


class Bankruptcy(models.Model):
    """Uma por empresa, para sempre: é a chave que torna a decretação e o cooldown idempotentes (§25.6)."""

    company = models.OneToOneField("companies.Company", on_delete=models.PROTECT, related_name="bankruptcy")
    owner = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="bankruptcies")      # quem era o Dono na decretação
    default_since = models.BigIntegerField()                        # início da inadimplência que levou à falência
    decreed_at = models.BigIntegerField()
    deadline_at = models.BigIntegerField()                          # fim do prazo de liquidação (F1)
    status = models.CharField(max_length=12, choices=_choices(BankruptcyStatus), default=BankruptcyStatus.LIQUIDATING.value)
    closed_at = models.BigIntegerField(null=True, blank=True)
    debts_at_decree = models.BigIntegerField()                      # dívida aberta logo após a decretação (inclui multas de contrato)
    losses = models.BigIntegerField(default=0)                      # o que os credores não receberam (F10)
    returned_to_owner = models.BigIntegerField(default=0)           # sobra depois de todas as dívidas (§25.5)
    detail = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=(Q(status="closed", closed_at__isnull=False) | Q(status="liquidating", closed_at__isnull=True)),
                                   name="bankruptcy_closed_has_date"),
            models.CheckConstraint(condition=Q(losses=0) | Q(returned_to_owner=0), name="bankruptcy_no_surplus_with_losses"),
        ]


class LiquidationLot(models.Model):
    """Um ativo em leilão. A mesma linha atravessa as três fases; o preço mínimo cai a cada fase sem venda."""

    bankruptcy = models.ForeignKey(Bankruptcy, on_delete=models.PROTECT, related_name="lots")
    kind = models.CharField(max_length=8, choices=_choices(AssetKind))
    product = models.ForeignKey("catalog.Product", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    quantity = models.PositiveBigIntegerField(null=True, blank=True)
    land = models.ForeignKey("geography.Lot", null=True, blank=True, on_delete=models.PROTECT, related_name="liquidations")
    reference_cents = models.BigIntegerField()                      # valor de referência do conjunto (F1/F2), congelado na decretação
    reference_source = models.CharField(max_length=20)              # market_24h | base_price | property_market | property_parametric
    status = models.CharField(max_length=8, choices=_choices(LotStatus), default=LotStatus.OPEN.value)
    tranche = models.PositiveSmallIntegerField(default=0)
    min_bid_cents = models.BigIntegerField()
    ends_at = models.BigIntegerField()                              # fim da fase corrente
    top_bid_cents = models.BigIntegerField(null=True, blank=True)
    top_bidder_kind = models.CharField(max_length=10, blank=True, default="")
    top_bidder_id = models.BigIntegerField(null=True, blank=True)
    bids = models.PositiveIntegerField(default=0)
    closed_at = models.BigIntegerField(null=True, blank=True)
    ledger_key = models.CharField(max_length=120, blank=True, default="")

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=(Q(kind="stock", product__isnull=False, quantity__gt=0, land__isnull=True)
                                              | Q(kind="property", product__isnull=True, quantity__isnull=True, land__isnull=False)),
                                   name="liquidationlot_asset_matches_kind"),
            models.CheckConstraint(condition=Q(min_bid_cents__gt=0) & Q(reference_cents__gt=0), name="liquidationlot_prices_positive"),
            models.UniqueConstraint(fields=["land"], condition=Q(status="open"), name="liquidationlot_one_open_per_land"),
        ]
        indexes = [models.Index(fields=["status", "ends_at"], name="liquidationlot_status_ends")]


class LiquidationBid(_Immutable):
    lot = models.ForeignKey(LiquidationLot, on_delete=models.PROTECT, related_name="bid_rows")
    sequence = models.PositiveIntegerField()
    tranche = models.PositiveSmallIntegerField()
    bidder_kind = models.CharField(max_length=10)
    bidder_id = models.BigIntegerField()
    amount_cents = models.BigIntegerField()
    acted_by = models.BigIntegerField()
    at = models.BigIntegerField()

    class Meta:
        ordering = ["lot_id", "sequence"]
        constraints = [models.UniqueConstraint(fields=["lot", "sequence"], name="liquidationbid_unique_sequence")]


class CreditorLoss(_Immutable):
    """F10: o que um credor deixou de receber numa obrigação encerrada pela falência. A obrigação e os lançamentos continuam no registro monetário."""

    bankruptcy = models.ForeignKey(Bankruptcy, on_delete=models.PROTECT, related_name="creditor_losses")
    obligation_id = models.BigIntegerField(unique=True)
    creditor_kind = models.CharField(max_length=14)
    creditor_id = models.BigIntegerField()
    nature = models.CharField(max_length=32)
    amount = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="creditorloss_positive")]


class PublicStockItem(models.Model):
    """Estoque institucional da União (F3). Sem limite de capacidade; o uso e o leilão posterior são decisões do poder público (09, 19)."""

    product = models.OneToOneField("catalog.Product", on_delete=models.PROTECT, related_name="public_stock")
    quantity = models.PositiveBigIntegerField(default=0)
    quality = models.DecimalField(max_digits=14, decimal_places=6, null=True, blank=True)


class PublicStockMovement(_Immutable):
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="public_stock_movements")
    delta = models.BigIntegerField()
    quantity_after = models.BigIntegerField()
    key = models.CharField(max_length=120, unique=True)
    origin = models.CharField(max_length=60)
    at = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
