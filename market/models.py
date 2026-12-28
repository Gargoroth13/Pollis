"""
Transparência de Mercado (design/17): histórico bruto de vendas, agregados diários por produto e histórico agregado de custos
da empresa. O histórico é IMUTÁVEL; os agregados são derivados e podem ser recalculados (a auditoria confere).
"""
from django.db import models
from django.db.models import F, Q

from .constants import Channel, OfferStatus, OrderStatus, PartyKind


def _choices(enum_cls):
    return [(m.value, m.name) for m in enum_cls]


class MarketImmutableError(Exception):
    code = "MARKET_IMMUTABLE"


class MarketTransaction(models.Model):
    """
    UMA venda concluída (17.2). Só nasce depois de o dinheiro ter se movido: `ledger_key` aponta a transação do registro monetário
    (natureza `SALE`, do comprador ao vendedor, pelo valor total). Valores inteiros: preço em centavos por unidade.
    `buyer_*`/`seller_*` são ids simples (jogador ou empresa), sem chave estrangeira.
    """

    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="market_transactions")
    quantity = models.BigIntegerField()
    unit_price_cents = models.BigIntegerField()
    total_cents = models.BigIntegerField()
    at = models.BigIntegerField()
    competence_day = models.IntegerField()
    buyer_kind = models.CharField(max_length=10, choices=_choices(PartyKind))
    buyer_id = models.BigIntegerField()
    seller_kind = models.CharField(max_length=10, choices=_choices(PartyKind))
    seller_id = models.BigIntegerField()
    channel = models.CharField(max_length=16, choices=_choices(Channel))
    ledger_key = models.CharField(max_length=200, unique=True)
    created_real = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="markettx_quantity_positive"),
            models.CheckConstraint(condition=Q(unit_price_cents__gt=0), name="markettx_price_positive"),
            models.CheckConstraint(condition=Q(total_cents=F("quantity") * F("unit_price_cents")), name="markettx_total_is_qty_times_price"),
        ]
        indexes = [models.Index(fields=["product", "at"], name="markettx_product_at"),
                   models.Index(fields=["buyer_kind", "buyer_id", "competence_day"], name="markettx_buyer_day"),
                   models.Index(fields=["seller_kind", "seller_id", "competence_day"], name="markettx_seller_day"),
                   models.Index(fields=["competence_day"], name="markettx_day")]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise MarketImmutableError("transações de mercado são imutáveis")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise MarketImmutableError("transações de mercado são imutáveis")


class DailyProductStat(models.Model):
    """
    Agregado diário por produto (17.10, 17.19): só de dias JÁ FECHADOS. Vendas (nº, quantidade, valor, menor/maior preço) e usos
    reais (produção e consumo). `min/max_price_cents` NULL = nenhuma venda no dia (≠ 0). `available_stock` NULL = a oferta do Mercado
    ainda não existe/não foi informada (≠ 0).
    """

    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="daily_stats")
    day = models.IntegerField()
    transactions = models.IntegerField(default=0)
    volume = models.BigIntegerField(default=0)
    value_cents = models.BigIntegerField(default=0)
    min_price_cents = models.BigIntegerField(null=True, blank=True)
    max_price_cents = models.BigIntegerField(null=True, blank=True)
    production = models.BigIntegerField(default=0)
    consumption = models.BigIntegerField(default=0)
    available_stock = models.BigIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["day", "product_id"]
        constraints = [models.UniqueConstraint(fields=["product", "day"], name="dailyproductstat_unique")]
        indexes = [models.Index(fields=["day"], name="dailyproductstat_day")]


class ReferencePrice(models.Model):
    """O preço dinâmico de referência de um produto num dia FECHADO, com tudo o que o explica (P-03; `pricing.py`). Um por produto e dia, nunca alterado."""

    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="reference_prices")
    day = models.IntegerField()
    price_cents = models.DecimalField(max_digits=20, decimal_places=4)
    previous_cents = models.DecimalField(max_digits=20, decimal_places=4)
    base_cents = models.DecimalField(max_digits=20, decimal_places=4)
    market_cents = models.DecimalField(max_digits=20, decimal_places=4, null=True)          # mediana das vendas válidas; NULL = não houve o bastante
    units = models.BigIntegerField()
    buyers = models.IntegerField()
    sellers = models.IntegerField()
    confidence = models.DecimalField(max_digits=5, decimal_places=4)
    pressure = models.DecimalField(max_digits=5, decimal_places=4)
    stock = models.BigIntegerField()
    ordered = models.BigIntegerField()
    excluded_related = models.BigIntegerField()
    excluded_circular = models.BigIntegerField()
    computed_at = models.BigIntegerField()
    explained = models.JSONField(default=dict)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["product", "day"], name="referenceprice_one_per_day"),
                       models.CheckConstraint(condition=Q(price_cents__gt=0), name="referenceprice_positive")]


class CompanyCostDay(models.Model):
    """Custo diário agregado da empresa por categoria (17.16): `input:<produto>`, `salaries`, `taxes`. Dia fechado; derivado."""

    company_id = models.BigIntegerField()
    day = models.IntegerField()
    category = models.CharField(max_length=80)
    amount_cents = models.BigIntegerField()

    class Meta:
        ordering = ["day", "company_id", "category"]
        constraints = [
            models.UniqueConstraint(fields=["company_id", "day", "category"], name="companycostday_unique"),
            models.CheckConstraint(condition=Q(amount_cents__gt=0), name="companycostday_positive"),
        ]
        indexes = [models.Index(fields=["company_id", "day"], name="companycostday_company_day")]


class RollupMark(models.Model):
    """Dia fechado já agregado (idempotência do fechamento). Um registro por dia."""

    day = models.IntegerField(unique=True)
    computed_at = models.BigIntegerField()

    class Meta:
        ordering = ["day"]


class Offer(models.Model):
    """
    Oferta de preço fixo de uma empresa (P1.05b). As unidades restantes ficam RESERVADAS no estoque dela: não viram insumo, não saem por contrato nem entram em outra
    oferta. Varejo vende a jogadores; os demais tipos vendem a empresas.
    """

    company = models.ForeignKey("companies.Company", on_delete=models.PROTECT, related_name="offers")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="+")
    unit_price_cents = models.BigIntegerField()
    quantity = models.BigIntegerField()
    remaining = models.BigIntegerField()
    status = models.CharField(max_length=10, choices=_choices(OfferStatus), default=OfferStatus.OPEN.value)
    created_by = models.BigIntegerField()
    created_at = models.BigIntegerField()
    closed_at = models.BigIntegerField(null=True, blank=True)
    sales = models.PositiveIntegerField(default=0)                 # número de vendas: a chave de cada uma é (oferta, sequência)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0, unit_price_cents__gt=0, remaining__gte=0, remaining__lte=F("quantity")), name="offer_values_valid"),
            models.CheckConstraint(condition=Q(status="open", remaining__gt=0, closed_at__isnull=True) | (~Q(status="open") & Q(closed_at__isnull=False)), name="offer_open_has_units"),
        ]
        indexes = [models.Index(fields=["product", "status", "unit_price_cents"], name="offer_shelf"), models.Index(fields=["status", "unit_price_cents"], name="offer_by_price"),
                   models.Index(fields=["status", "created_at"], name="offer_by_date"), models.Index(fields=["status", "remaining"], name="offer_by_quantity"),
                    models.Index(fields=["company", "product", "status"], name="offer_reserved")]


class PurchaseOrder(models.Model):
    """Ordem de compra (P1.05c): o preço e a quantidade que alguém quer, com o dinheiro reservado. `hold` guarda `remaining × unit_price_cents` enquanto ela está aberta."""

    buyer_kind = models.CharField(max_length=10, choices=[("player", "PLAYER"), ("company", "COMPANY")])
    buyer_id = models.BigIntegerField()
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="+")
    unit_price_cents = models.BigIntegerField()
    quantity = models.BigIntegerField()
    remaining = models.BigIntegerField()
    hold = models.ForeignKey("ledger.Hold", null=True, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=10, choices=_choices(OrderStatus), default=OrderStatus.OPEN.value)
    fills = models.PositiveIntegerField(default=0)                 # número de entregas: a chave de cada uma é (ordem, sequência)
    created_by = models.BigIntegerField()
    created_at = models.BigIntegerField()
    closed_at = models.BigIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0, unit_price_cents__gt=0, remaining__gte=0, remaining__lte=F("quantity")), name="order_values_valid"),
            models.CheckConstraint(condition=Q(status="open", remaining__gt=0, closed_at__isnull=True) | (~Q(status="open") & Q(closed_at__isnull=False)), name="order_open_has_units"),
        ]
        indexes = [models.Index(fields=["status", "product", "-unit_price_cents"], name="order_by_price"), models.Index(fields=["buyer_kind", "buyer_id", "status"], name="order_by_buyer")]
