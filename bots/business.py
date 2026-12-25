"""
O que o Dono vê nas próprias empresas e que pede uma providência: mercadoria parada sem anúncio e gente trabalhando sem insumo (ou loja com Vendedor e prateleira vazia). É a informação da página
"Empresas" do jogador, resumida; nada de empresa alheia. Alimenta a observação e a heurística auxiliar `business` (21 §21.59).
"""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Set, Tuple

from catalog import services as catalog
from companies import production, stock
from companies.constants import CompanyType, PositionKind, PositionStatus
from companies.models import Company, Position, StockItem

TO_SELL = 10                # unidades livres que já valem um anúncio
LOW_STOCK = 20              # abaixo disto o Dono pensa em repor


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
