"""
Parâmetros das obras públicas. A estrutura é do design (09 §14-15; 10 §18-20: imóvel definido, valor previamente definido, margem limitada). Os números são `[PROV]` pela regra do GD de
2026-10-14 (Q3): pontos de partida do Bot Test, auditáveis aqui. Os trabalhos e a estrela mínima dos prédios públicos estão em `companies.params.CONSTRUCTION_PROJECTS`.
"""
from __future__ import annotations

from decimal import Decimal
from typing import List

from companies.params import ProvisionalRow

MARGIN = Decimal("0.20")                    # 10 §19: "margem limitada" → o preço não passa do valor de referência da construção × (1 + margem)
DEADLINE_DAYS = 60                          # 09 §14: duração; vencido o prazo sem conclusão, o governo pode desfazer
SOURCE = "GD 2026-10-14 Q3 [PROV]; 09 §14, 10 §19"


def provisional_table() -> List[ProvisionalRow]:
    return [ProvisionalRow("works", "margin", str(MARGIN), "margem máxima do contrato público sobre o valor de referência da construção", SOURCE),
            ProvisionalRow("works", "deadline_days", str(DEADLINE_DAYS), "prazo da obra depois de contratada", SOURCE)]
