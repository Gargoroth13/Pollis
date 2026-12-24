"""Parâmetros `[PROV]` do Mercado (regra do GD de 2026-10-14, Q3): valores de partida, em tabela auditável."""
from __future__ import annotations

from typing import List

from companies.params import ProvisionalRow

WINDOW_24H = 86_400
REFERENCE_MIN_SALES = 5        # vendas entre partes não relacionadas nas últimas 24 h para o preço de mercado valer como avaliação (D-12)
REFERENCE_MIN_BUYERS = 3       # compradores distintos nessas vendas


def provisional_table() -> List[ProvisionalRow]:
    return [ProvisionalRow("market", "reference_min_sales", str(REFERENCE_MIN_SALES), "vendas mínimas para o preço de mercado valer como avaliação", "D-12, GD 2026-12-24 [PROV]"),
            ProvisionalRow("market", "reference_min_buyers", str(REFERENCE_MIN_BUYERS), "compradores distintos mínimos", "D-12, GD 2026-12-24 [PROV]")]
