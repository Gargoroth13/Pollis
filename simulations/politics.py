"""
D-13: ganho de skill por cargo e perda do mandato por inatividade (06 §06.13, §06.27). Compara com quem trabalha e estuda, mede quem perderia o mandato e o que um falso ativo consegue.
"""
from __future__ import annotations

import random
from typing import Any, Dict, List

# PROPOSTA: pontos de Inteligência e de Carisma por dia de mandato. Referência: Estudar rende 1 ponto de base por ação e Trabalhar 0,5 (01 [PROV]).
SKILL_PER_DAY = {"deputy": 1.0, "mayor": 1.5, "governor": 2.0, "president": 3.0}
WINDOW_DAYS, REVIEW_DAYS, MIN_DAYS_ACTIVE, WARNINGS = 10, 10, 2, (5, 8)          # PROPOSTA


def ordinary_day(actions: int, study_share: float) -> float:
    """Pontos somados de skill num dia de quem divide as ações entre Estudar (1 em cada uma das 3) e Trabalhar (0,5 nas duas do exemplo do 01)."""
    study = round(actions * study_share)
    return study * 3 * 1.0 + (actions - study) * 2 * 0.5


def removed(presence: float, acts: float, *, window: int, min_days: int, mandate: int = 30, away: int = 0, n: int = 20_000, seed: int = 1) -> float:
    """
    Fração dos mandatos perdidos. `presence`: chance de entrar num dia; `acts`: chance de fazer pelo menos uma ação relevante no dia em que entrou; `away`: dias seguidos de ausência.
    Perde quem passa `window` dias sem ação relevante E teve menos de `min_days` dias com ação relevante no período de avaliação (as duas condições do 06.27).
    """
    rng, lost = random.Random(seed), 0
    for _ in range(n):
        start = rng.randrange(max(1, mandate - away)) if away else -1
        history: List[bool] = []
        last = 0
        for day in range(1, mandate + 1):
            ok = not (start <= day < start + away) and rng.random() < presence * acts
            history.append(ok)
            last = day if ok else last
            if day - last >= window and sum(history[-REVIEW_DAYS:]) < min_days:
                lost += 1
                break
    return round(lost / n, 4)


PROFILES = {"dedicado": (0.95, 0.8, 0), "regular": (0.7, 0.6, 0), "ocasional": (0.45, 0.5, 0), "entra_e_nao_governa": (1.0, 0.05, 0), "abandonou": (0.0, 0.0, 0), "regular_viaja_5_dias": (0.7, 0.6, 5),
            "regular_viaja_10_dias": (0.7, 0.6, 10)}


def run() -> Dict[str, Any]:
    out = [{"window": w, **{k: removed(p, a, window=w, min_days=MIN_DAYS_ACTIVE, away=away, n=10_000) for k, (p, a, away) in PROFILES.items()}} for w in (3, 5, 7, 10, 14)]
    return {"skill_per_day": SKILL_PER_DAY, "ordinary_day_points": {"10 ações, metade estudo": ordinary_day(10, 0.5), "10 ações, só trabalho": ordinary_day(10, 0), "10 ações, só estudo": ordinary_day(10, 1)},
            "office_day_points": {k: 2 * v for k, v in SKILL_PER_DAY.items()}, "removed_by_window": out, "mandate_days": 30, "review_days": REVIEW_DAYS, "min_days_active": MIN_DAYS_ACTIVE, "window_proposed": WINDOW_DAYS}
