"""
Parâmetros da Política. Os que são LEI (11 §11.2, §11.4) têm aqui só o PADRÃO do catálogo; quem aplica lê a lei em vigor (`rules`). O que o design manda
parametrizar mas não define fica None (NULL ≠ 0): o efeito correspondente fica desligado e a lacuna está em `DECISOES_PENDENTES.md`.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from companies.params import ProvisionalRow

DAY = 86_400
REGISTRATION_SECONDS = 3 * DAY                  # 06.6: dias 1 a 3
VOTING_SECONDS = 4 * DAY                        # 06.6: dias 4 a 7
MIN_DEPUTIES, PLAYERS_PER_DEPUTY = 5, 500       # 06.18: max(5, floor(residentes / 500))

# padrões das leis (11 §11.2 e §11.4)
CANDIDATE_ACCOUNT_DAYS = 90
CANDIDATE_CHARISMA = 10
EXPERIENCE_TERMS = 1
MAX_CONSECUTIVE_TERMS = 2
TERM_MONTHS: Dict[str, int] = {"president": 6, "governor": 6, "mayor": 4, "deputy": 6}
SALARY_MULTIPLIER: Dict[str, int] = {"president": 10, "governor": 8, "mayor": 7, "deputy": 7}

# 06.13 e 06.27/06.34: "parâmetros do sistema", sem valor em nenhum documento
DAILY_SKILL_GAIN: Dict[str, Optional[dict]] = {"president": None, "governor": None, "mayor": None, "deputy": None}
INACTIVITY_WINDOW_SECONDS: Optional[int] = None
MIN_RELEVANT_ACTIONS: Optional[int] = None

DIPLOMAS_FOR_PRESIDENT = frozenset({"engineering", "law", "medicine", "administration", "economics"})      # 06.3; 11 §11.4.1: fixo, não é lei; lista do GD de 2026-12-27 (4.8)


def provisional_table() -> List[ProvisionalRow]:
    rows = [ProvisionalRow("politics", "registration_seconds", str(REGISTRATION_SECONDS), "candidaturas: dias 1 a 3", "06 §06.6", status="GD"),
            ProvisionalRow("politics", "voting_seconds", str(VOTING_SECONDS), "votação: dias 4 a 7", "06 §06.6", status="GD"),
            ProvisionalRow("politics", "deputies", f"max({MIN_DEPUTIES}, residentes/{PLAYERS_PER_DEPUTY})", "cadeiras da Câmara", "06 §06.18", status="GD"),
            ProvisionalRow("politics", "candidate_account_days", str(CANDIDATE_ACCOUNT_DAYS), "padrão da lei", "11 §11.4", status="GD"),
            ProvisionalRow("politics", "candidate_charisma", str(CANDIDATE_CHARISMA), "padrão da lei", "11 §11.4", status="GD"),
            ProvisionalRow("politics", "experience_terms", str(EXPERIENCE_TERMS), "padrão das leis de experiência", "11 §11.4", status="GD"),
            ProvisionalRow("politics", "max_consecutive_terms", str(MAX_CONSECUTIVE_TERMS), "padrão da lei", "11 §11.4", status="GD"),
            ProvisionalRow("politics", "inactivity_window_seconds", str(INACTIVITY_WINDOW_SECONDS), "perda por AFK desligada até haver valor", "06 §06.27", status="UNSPECIFIED"),
            ProvisionalRow("politics", "min_relevant_actions", str(MIN_RELEVANT_ACTIONS), "idem", "06 §06.27", status="UNSPECIFIED")]
    for office in TERM_MONTHS:
        rows.append(ProvisionalRow("politics", f"term_months.{office}", str(TERM_MONTHS[office]), "padrão da lei", "06 §06.10; 11 §11.4", status="GD"))
        rows.append(ProvisionalRow("politics", f"salary_multiplier.{office}", str(SALARY_MULTIPLIER[office]), "× salário mínimo; padrão da lei", "11 §11.2", status="GD"))
        rows.append(ProvisionalRow("politics", f"daily_skill_gain.{office}", str(DAILY_SKILL_GAIN[office]), "ganho diário de Inteligência e Carisma: sem valor", "06 §06.13",
                                   status="UNSPECIFIED"))
    return rows
