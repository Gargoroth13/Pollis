"""
Referência de mercado de um produto que serve para AVALIAR (liquidação, 25 F2; D-12 do GD, 2026-12-24): o preço médio das vendas de 24 h, contando só negócios entre partes que não se
relacionam, e só quando há vendas bastantes. Uma venda por um centavo entre duas empresas do mesmo Dono não muda a avaliação de nada.

É diferente do preço médio de `stats` (transparência, 17): aquele mostra tudo o que aconteceu; este decide o que é referência.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, Optional, Tuple

from companies.related import controllers

from . import params
from .models import MarketTransaction
from .params import WINDOW_24H


def valid_reference(product_id: int, now: int) -> Tuple[Optional[Decimal], Dict[str, Any]]:
    """(centavos por unidade ou None, o que foi considerado)."""
    rows = list(MarketTransaction.objects.filter(product_id=product_id, at__gt=now - WINDOW_24H, at__lte=now).values_list("buyer_kind", "buyer_id", "seller_kind", "seller_id", "quantity", "total_cents"))
    who = controllers([(r[0], r[1]) for r in rows] + [(r[2], r[3]) for r in rows])
    fair = [r for r in rows if who[(r[0], r[1])] is None or who[(r[0], r[1])] != who[(r[2], r[3])]]
    buyers = {(r[0], r[1]) for r in fair}
    why = {"sales": len(rows), "between_related_parties": len(rows) - len(fair), "distinct_buyers": len(buyers), "min_sales": params.REFERENCE_MIN_SALES, "min_buyers": params.REFERENCE_MIN_BUYERS}
    if len(fair) < params.REFERENCE_MIN_SALES or len(buyers) < params.REFERENCE_MIN_BUYERS:
        return None, why
    return Decimal(sum(r[5] for r in fair)) / Decimal(sum(r[4] for r in fair)), why
