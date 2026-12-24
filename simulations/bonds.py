"""
D-19: limites dos títulos públicos. Receita diária incerta, gasto perto da receita, dívida até o limite, vencimento em parcela única. Mede calote e quanto um governante tiraria comprando o
próprio título.
"""
from __future__ import annotations

import random
from typing import Any, Dict

MAX_RATE_PER_30_DAYS, MAX_TERM_DAYS, DEBT_CAP = 0.05, 60, 0.20                # PROPOSTA: juros simples por 30 dias; prazo; dívida total (principal + juros) ÷ receita de 30 dias


def default_rate(cap: float, rate: float, term: int, *, spend: float = 0.95, volatility: float = 0.3, shock: float = 0.2, n: int = 10_000, seed: int = 1) -> Dict[str, float]:
    """Um governo com caixa de 10 dias de receita emite até dever `cap` × receita de 30 dias, gasta o dinheiro, e no vencimento precisa pagar tudo."""
    rng, late, short = random.Random(seed), 0, 0.0
    revenue = 1.0                                                            # por dia
    due = cap * 30 * revenue
    for _ in range(n):
        cash, crisis = 10.0, rng.randrange(max(1, term - 10)) if rng.random() < shock * term / 30 else None
        for day in range(term):
            got = max(0.0, rng.gauss(revenue, volatility)) * (0.5 if crisis is not None and crisis <= day < crisis + 10 else 1)
            cash += got - spend * revenue * (1 if cash > 0 else 0.7)
            cash = max(cash, 0.0)
        if cash < due:
            late += 1
            short += (due - cash) / due
    return {"cap": cap, "rate_30d": rate, "term": term, "late": round(late / n, 4), "mean_shortfall_when_late": round(short / late, 3) if late else 0.0}


def self_dealing(rate: float, cap: float, days: int, max_term: int = MAX_TERM_DAYS) -> float:
    """Juros que um governante tiraria do próprio governo em `days` dias, com a dívida sempre no limite, em % da receita de 30 dias."""
    return round(100 * cap / (1 + rate) * rate * days / 30, 3)


def run() -> Dict[str, Any]:
    return {"proposal": {"max_rate_per_30_days": MAX_RATE_PER_30_DAYS, "max_term_days": MAX_TERM_DAYS, "debt_cap": DEBT_CAP},
            "default": [default_rate(c, MAX_RATE_PER_30_DAYS, t) for t in (15, 30, 60, 90) for c in (0.1, 0.2, 0.3, 0.5, 1.0)],
            "default_by_spending": [{"spend": s, **default_rate(DEBT_CAP, MAX_RATE_PER_30_DAYS, 30, spend=s)} for s in (0.85, 0.9, 0.95, 1.0)],
            "self_dealing_pct_of_revenue_30d": {f"{int(r * 100)}% por 30 dias": self_dealing(r, DEBT_CAP, 30) for r in (0.02, 0.05, 0.1, 0.3)}}
