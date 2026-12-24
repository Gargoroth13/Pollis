"""
O que o Dono vê nas próprias empresas e que pede uma providência: mercadoria parada sem anúncio e gente trabalhando sem insumo (ou loja com Vendedor e prateleira vazia). É a informação da página
"Empresas" do jogador, resumida; nada de empresa alheia. Alimenta a observação e a heurística auxiliar `business` (21 §21.59).
"""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, FrozenSet, List, Set, Tuple

from django.db.models import Sum

from catalog import services as catalog
from catalog.models import Product
from companies import production, stock
from companies.constants import CompanyType, PositionKind, PositionStatus
from companies.models import Company, Position, StockItem, StockMovement
from core.readscope import memo
from market.models import Offer, PurchaseOrder

TO_SELL = 10                # unidades livres que já valem um anúncio
LOW_STOCK = 20              # abaixo disto o Dono pensa em repor
SCARCE = 20                 # alimento com menos unidades anunciadas do que isto no país inteiro está em falta
IDLE_SECONDS = 2 * 86_400   # sem produzir há dois dias, a empresa está parada


def inputs_of(company_id: int) -> Set[str]:
    """Insumos da receita do produto atual (vazio: Matriz, Varejo ou empresa sem produto)."""
    line = production.line_of(company_id)
    recipe = catalog.recipe_of(line.product.key) if line is not None and line.product_id else None
    return {i.key for i in recipe.inputs} if recipe is not None else set()


def needs(owned: List[int]) -> Tuple[Set[int], Set[int]]:
    """(empresas com mercadoria parada, empresas que precisam repor)."""
    if not owned:
        return set(), set()
    kinds = dict(Company.objects.filter(pk__in=owned).values_list("pk", "type"))
    staff: Dict[int, Set[str]] = defaultdict(set)
    for pk, kind in Position.objects.filter(company_id__in=owned, status=PositionStatus.FILLED.value).values_list("company_id", "kind"):
        staff[pk].add(kind)
    have: Dict[int, Dict[str, Tuple[int, int]]] = defaultdict(dict)
    for pk, key, product_id, quantity in StockItem.objects.filter(company_id__in=owned, quantity__gt=0).values_list("company_id", "product__key", "product_id", "quantity"):
        have[pk][key] = (product_id, quantity)
    idle, short = set(), set()
    for pk in owned:
        inputs = inputs_of(pk)
        if any(q >= TO_SELL and q - stock.reserved_of(pk, product_id) >= TO_SELL for key, (product_id, q) in have[pk].items() if key not in inputs):
            idle.add(pk)
        if kinds[pk] == CompanyType.RETAIL.value:
            if PositionKind.SALESPERSON.value in staff[pk] and sum(q for _, q in have[pk].values()) < LOW_STOCK:
                short.add(pk)
        elif inputs and PositionKind.WORKER.value in staff[pk] and any(have[pk].get(k, (0, 0))[1] < LOW_STOCK for k in inputs):
            short.add(pk)
    return idle, short


@memo
def on_sale() -> Dict[str, int]:
    """Unidades anunciadas de cada produto no país inteiro (público)."""
    return dict(Offer.objects.filter(status="open").values_list("product__key").annotate(n=Sum("remaining")).order_by())


def can_start(product_key: str) -> bool:
    """Todos os insumos da receita estão à venda agora (ou o produto não leva insumo)."""
    recipe = catalog.recipe_of(product_key)
    return recipe is None or all(on_sale().get(i.key, 0) >= SCARCE for i in recipe.inputs)


@memo
def in_short_supply() -> FrozenSet[str]:
    """
    O que falta no Mercado, pela informação pública dele: alimento quase sem anúncio, produto que alguém pediu numa ordem de compra e os insumos desses que também não estão à venda.
    É como um jogador atento descobre o que vale a pena produzir (21: adaptação à escassez).
    """
    missing = lambda key: on_sale().get(key, 0) < SCARCE                                                                  # noqa: E731
    foods = Product.objects.filter(food__nutrition_amount__gt=0).values_list("key", flat=True)
    short = {k for k in foods if missing(k)} | set(PurchaseOrder.objects.filter(status="open").values_list("product__key", flat=True).distinct())
    for key in list(short):
        recipe = catalog.recipe_of(key)
        short |= {i.key for i in recipe.inputs if missing(i.key)} if recipe is not None else set()
    return frozenset(short)


def idle(company_id: int, now: int) -> bool:
    """A empresa escolheu um produto há mais de dois dias e não produziu nada nesse tempo."""
    line = production.line_of(company_id)
    if line is None or line.selected_at is None or now - line.selected_at < IDLE_SECONDS:
        return False
    return not StockMovement.objects.filter(company_id=company_id, operation="production", at__gt=now - IDLE_SECONDS).exists()
