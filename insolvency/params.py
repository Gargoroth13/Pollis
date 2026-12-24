"""Parâmetros da liquidação (design/25 §25.6-25.7, GD 2026-11-27): aprovados como [PROV], calibráveis no Bot Test."""
from __future__ import annotations

from typing import List, Tuple

from companies.params import ProvisionalRow

DAY = 86_400
# (dia final da fase, fração do valor de referência em %): dias 1–10 a 100%, 11–20 a 75%, 21–30 a 50% (F1/F2)
TRANCHES: Tuple[Tuple[int, int], ...] = ((10, 100), (20, 75), (30, 50))
LIQUIDATION_DAYS = TRANCHES[-1][0]
COOLDOWN_SECONDS_PER_BANKRUPTCY = 30 * DAY          # §25.6 / F5: por empresa falida, acumulável
MIN_BID_INCREMENT_CENTS = 1                         # o mesmo do leilão de lotes (10 §4.1: "podem aumentar o valor")

SOURCE = "design/25; GD 2026-11-27 [PROV]"


def provisional_table() -> List[ProvisionalRow]:
    return [
        ProvisionalRow("insolvency", "tranches", ",".join(f"{d}:{p}%" for d, p in TRANCHES), "preço mínimo por fase do leilão (F1/F2)", SOURCE),
        ProvisionalRow("insolvency", "cooldown_seconds_per_bankruptcy", str(COOLDOWN_SECONDS_PER_BANKRUPTCY), "cooldown por empresa falida (F5)", SOURCE),
        ProvisionalRow("insolvency", "min_bid_increment_cents", str(MIN_BID_INCREMENT_CENTS), "qualquer aumento (10 §4.1)", SOURCE),
    ]
