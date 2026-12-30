"""
Onde há lugar para uma empresa nova (GD 2026-12-30, seções 7 e 11). No ensaio de 90 dias com os Donos administrando, três lojas novas abriram num varejo que já perdia dinheiro, enquanto o único moinho
de farinha vendia pelo dobro do que o trigo e o trabalho custavam: quem abria empresa sorteava o ramo.

A conta é a de qualquer interessado com a página do Mercado aberta, e usa só o que ela mostra a todos: as referências, os anúncios abertos e as unidades negociadas nos últimos dias.

  o que um Trabalhar rende   unidades × (preço já sem o imposto − insumos) − o salário inicial de `firm.first_wage`
  há lugar                   alguém comprou nos últimos dias, ou falta; e o que está anunciado não passa de `GLUT_DAYS` dias de vendas
  cabe mais um               a parte de cada vendedor, com um a mais, ainda paga duas pessoas a semana toda, quem trabalha e o Dono. Sem isto, seis lojas dividiam o pão de quarenta pessoas

É uma leitura, não uma trava: o Bot curioso (`EXPLORE`) ainda abre outra coisa, e quem decide é a política. Desligado junto com `management`.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Dict, List, Optional

from django.db.models import Count, Sum

from catalog import services as catalog
from catalog.constants import Sector
from catalog.models import Product
from companies import legal, params as company_params, production
from companies.constants import CompanyType
from core import clock
from core.readscope import memo
from ledger.money import competence_day_of
from market import pricing
from market.models import MarketTransaction, Offer

from . import business, firm

WINDOW, GLUT_DAYS = 7, 5
EXPLORE = 0.1                                  # abrir ou produzir algo que a conta não recomenda
RAW = {Sector.AGRO.value, Sector.EXTRACTIVE.value, Sector.MINING.value}


@memo
def _traded(stores: bool) -> Dict[str, int]:
    """Unidades negociadas nos últimos `WINDOW` dias completos, nas lojas ou entre empresas."""
    today = competence_day_of(clock.now())
    rows = MarketTransaction.objects.filter(competence_day__gte=today - WINDOW, competence_day__lt=today)
    rows = rows.filter(buyer_kind="player") if stores else rows.exclude(buyer_kind="player")
    return dict(rows.order_by().values_list("product__key").annotate(n=Sum("quantity")))


@memo
def _offered(stores: bool) -> Dict[str, int]:
    rows = Offer.objects.filter(status="open")
    rows = rows.filter(company__type=CompanyType.RETAIL.value) if stores else rows.exclude(company__type=CompanyType.RETAIL.value)
    return dict(rows.order_by().values_list("product__key").annotate(n=Sum("remaining")))


def room(product: str, stores: bool = False) -> bool:
    """Vende-se, e o que está anunciado não chega a `GLUT_DAYS` dias de vendas; ou falta no Mercado."""
    sold = _traded(stores).get(product, 0)
    if not sold:
        return not stores and product in business.in_short_supply()
    return _offered(stores).get(product, 0) * WINDOW <= GLUT_DAYS * sold


@memo
def _sellers(stores: bool) -> Dict[str, int]:
    """Empresas com anúncio aberto de cada produto (o Mercado mostra quem vende)."""
    rows = Offer.objects.filter(status="open")
    rows = rows.filter(company__type=CompanyType.RETAIL.value) if stores else rows.exclude(company__type=CompanyType.RETAIL.value)
    return dict(rows.order_by().values_list("product__key").annotate(n=Count("company", distinct=True)))


def fits_one_more(product: str, stores: bool, gain: Decimal, made: Decimal) -> bool:
    """`gain` é o que sobra de um Trabalhar que faz ou vende `made` unidades, já pago o salário. A fatia de quem chega precisa pagar quem trabalha e o Dono."""
    sold = _traded(stores).get(product, 0)
    if not sold:
        return True                                          # falta no Mercado: não há com quem dividir
    share = Decimal(sold) / (_sellers(stores).get(product, 0) + 1)
    return share * (gain + firm.first_wage()) / made >= 2 * firm.first_wage() * firm.WORKS_PER_DAY * WINDOW


def worth(product: str) -> Optional[Decimal]:
    """Centavos que sobram de um Trabalhar de iniciante fazendo o produto, às referências de hoje; None sem referência ou receita."""
    prices = lambda key: pricing.reference_of(catalog.get_product(key))                                  # noqa: E731
    price, recipe = prices(product), catalog.recipe_of(product)
    if price is None or not catalog.check_production_ready(product).ok:
        return None
    made = production.output_per_work(product, Decimal(1), Decimal(0)).value
    material = Decimal(0)
    if recipe is not None:
        paid = [(prices(i.key), i.quantity) for i in recipe.inputs]
        if any(p is None for p, _ in paid):
            return None
        material = sum(p * q for p, q in paid) / recipe.yield_quantity
    return made * (price * (1 - legal.sales_tax_rate()) - material) - firm.first_wage()


def store_worth(product: str) -> Optional[Decimal]:
    """O mesmo para uma loja: o menor preço nas lojas contra o menor preço de quem fornece."""
    cheapest = lambda rows: rows.order_by("unit_price_cents").values_list("unit_price_cents", flat=True).first()           # noqa: E731
    offers = Offer.objects.filter(status="open", product__key=product)
    sells, buys = cheapest(offers.filter(company__type=CompanyType.RETAIL.value)), cheapest(offers.exclude(company__type=CompanyType.RETAIL.value))
    if sells is None or buys is None:
        return None
    return company_params.SALES_CAPACITY_PER_WORK * (sells * (1 - legal.sales_tax_rate()) - buys) - firm.first_wage()


@memo
def chances() -> Dict[str, Dict[str, Decimal]]:
    """Por tipo de empresa: os produtos em que há lugar e que pagam o próprio trabalho, com o que sobra por Trabalhar."""
    out: Dict[str, Dict[str, Decimal]] = {CompanyType.MATRIX.value: {}, CompanyType.INDUSTRIAL.value: {}, CompanyType.RETAIL.value: {}}
    for product in Product.objects.filter(is_military=False):
        kind = CompanyType.MATRIX.value if product.sector in RAW else CompanyType.INDUSTRIAL.value
        if room(product.key) and (product.min_stars or 0) <= 1:
            gain = worth(product.key)
            if gain is not None and gain > 0 and fits_one_more(product.key, False, gain, production.output_per_work(product.key, Decimal(1), Decimal(0)).value):
                out[kind][product.key] = gain
        if room(product.key, stores=True):
            gain = store_worth(product.key)
            if gain is not None and gain > 0 and fits_one_more(product.key, True, gain, company_params.SALES_CAPACITY_PER_WORK):
                out[CompanyType.RETAIL.value][product.key] = gain
    if not any(_offered(True).values()) and _offered(False):                     # há mercadoria e nenhuma loja aberta para o público
        out[CompanyType.RETAIL.value] = {k: Decimal(1) for k in _offered(False)}
    return out


def sectors() -> List[str]:
    """Os tipos de empresa em que vale a pena abrir hoje."""
    return [kind for kind, products in chances().items() if products]


def products(kind: str, possible: List[str]) -> List[str]:
    """Do que a empresa pode fazer, o que rende perto do melhor (ao menos metade)."""
    good = {k: v for k, v in chances().get(kind, {}).items() if k in possible}
    best = max(good.values(), default=Decimal(0))
    return [k for k, v in good.items() if v * 2 >= best]
