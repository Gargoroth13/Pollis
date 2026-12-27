"""
Parâmetros de `19 — Militar`. Só entram os que o design ou o GD deram; o que o 19 §19.48 deixou como "parâmetro de balanceamento" fica `None` (NULL ≠ 0): a ação que
depende dele é recusada com `PARAM_UNSPECIFIED` e a lacuna está em `DECISOES_PENDENTES.md` (D-07, D-08).
"""
from __future__ import annotations

from typing import Dict, List, Optional

from companies.params import ProvisionalRow

from .constants import Rank

DAY = 86_400
VACANCY_PAY_DAYS = 7                                                                  # GD 2026-12-27 (D-18b): soldos em caixa exigidos para abrir vagas
MIN_SERVICE_SECONDS = 30 * DAY                                                        # 19.1.3: antes disso não é mobilizado
RANK_MULTIPLIER: Dict[Rank, int] = {Rank.SOLDIER: 1, Rank.CAPTAIN: 2, Rank.GENERAL: 4, Rank.MARSHAL: 6}        # 19.1 [PROV]; não são leis

MILITIA_FOUNDING_COST_CENTS: Optional[int] = None                                     # 19.7.1: "possui um custo monetário", sem valor
MILITIA_MEMBER_CAP: Optional[int] = None                                              # 19.8 (Sede): sem valor = sem teto aplicado
MIN_HEALTH: Optional[int] = None                                                      # 19.4: "limite definido", sem valor
MAX_DISTANCE: Optional[int] = None                                                    # 19.3: idem


def provisional_table() -> List[ProvisionalRow]:
    rows = [ProvisionalRow("military", "vacancy_pay_days", str(VACANCY_PAY_DAYS), "dias de soldo de toda a tropa, com as vagas, cobertos pelo caixa livre da União", "19 §19.1.1; GD 2026-12-27"),
            ProvisionalRow("military", "min_service_days", "30", "elegibilidade para mobilização", "19 §19.1.3", status="GD")]
    rows += [ProvisionalRow("military", f"rank_multiplier.{r.value}", str(m), "× salário mínimo; soldo", "19 §19.1; 11 §11.1.0") for r, m in RANK_MULTIPLIER.items()]
    rows += [ProvisionalRow("military", key, str(value), note, source, status="UNSPECIFIED") for key, value, note, source in (
        ("militia_founding_cost_cents", MILITIA_FOUNDING_COST_CENTS, "fundação recusada até haver valor", "19 §19.7.1"),
        ("militia_member_cap", MILITIA_MEMBER_CAP, "sem teto até haver valor", "19 §19.8"),
        ("min_health", MIN_HEALTH, "mobilização", "19 §19.4"), ("max_distance", MAX_DISTANCE, "mobilização", "19 §19.3"))]
    return rows
