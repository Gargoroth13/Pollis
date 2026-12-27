"""
Parâmetros das Escolas. O `03` (REVIEW) define a ESTRUTURA e manda manter tudo parametrizado (§27); os números marcados `[PROV]`
são iniciais, calibráveis nos testes com Bots, e estão numa tabela AUDITÁVEL (nenhum valor inventado fora daqui).
"""
from __future__ import annotations

from decimal import Decimal
from typing import Dict

from .constants import MAX_STARS, MIN_STARS

# 03 §4: vagas = residências possíveis no bairro × 1,5 ("O multiplicador deve ser parametrizado"). DEFINIDO no design.
CAPACITY_MULTIPLIER = Decimal("1.5")

# 03 §2/§13: estrela inicial da escola. `[PROV]`: o 03 não diz; segue o padrão das empresas (02 §25.1, GD 2026-10-19: 1★ [PROV]).
INITIAL_STARS = 1

# 03 §8: "escola 3★ → máximo de 1.000 materiais → qualidade base máxima de 1.000"; "a quantidade exata por estrela será definida
# posteriormente". `[PROV]`: reta que passa pelo único ponto dado (3★ = 1.000): 1★ 333, 2★ 667, 3★ 1.000, 4★ 1.333, 5★ 1.667.
MATERIALS_MAX_PER_STAR: Dict[int, int] = {n: round(1000 * n / 3) for n in range(MIN_STARS, MAX_STARS + 1)}

# 03 §9: "a taxa de decaimento será definida posteriormente". `[PROV]`: 2% do estoque do ciclo por dia (arredondado, HALF_EVEN).
MATERIAL_DECAY_RATE = Decimal("0.02")

# 03 §8: materiais → qualidade base 1:1 (o exemplo: máximo de 1.000 materiais ↔ qualidade base máxima de 1.000).
QUALITY_PER_MATERIAL = Decimal(1)

# 03 §19: "a referência atual é aproximadamente 1 mês". `[PROV]`: 30 dias de jogo para os três cursos.
COURSE_DAYS = 30
# Preço dos cursos (P-08; mandato do GD de 2026-12-27, 4.2): o Prefeito fixa o da universidade da cidade dele, dentro da lei nacional; a receita é do Município. Padrão até ele decidir. [PROV]
COURSE_PRICE_CENTS = {"medicine": 300_000, "engineering": 300_000, "law": 300_000, "pedagogy": 100_000, "administration": 150_000, "economics": 200_000, "architecture": 200_000}
COURSE_PRICE_FLOOR_CENTS, COURSE_PRICE_FLOOR_RANGE = 0, (0, 100_000)                    # padrão e faixa constitucional da lei
COURSE_PRICE_CEILING_CENTS, COURSE_PRICE_CEILING_RANGE = 500_000, (100_000, 2_000_000)

# Quem pode trabalhar na escola, pública ou particular (4.5 e 4.6): regra do GD.
DIPLOMAS_FOR_STAFF = {"teacher": frozenset({"pedagogy"}), "director": frozenset({"pedagogy", "administration"})}

# Escola particular: teto legal da mensalidade diária (03 §6.1: "podem ser afetados pela legislação"). None = sem teto, até uma lei fixar.
TUITION_CAP_CENTS = None
TUITION_CAP_RANGE = (1_000, 1_000_000)

# Evolução da escola (03 §13; 4.9) [PROV]
QUALITY_SHARE = Decimal("0.60")                                   # da qualidade máxima de materiais da estrela atual, em média
QUALITY_DAYS = 7                                                  # GD: média dos últimos sete dias
EXPANSION_DEADLINE_DAYS = 30

# Fase escolar (03 §16; 4.10): "aproximadamente 2 meses no servidor final". Simulações reduzem com `schools.phase_days`.
SCHOOL_PHASE_DAYS = 60
# Efeito da qualidade da escola em Estudar (P-11; 4.4): os quatro modelos do GD (mínimo, máximo); o B vale durante o desenvolvimento.
LEARNING_MODELS = {"A": (Decimal("0.80"), Decimal("1.20")), "B": (Decimal("0.50"), Decimal("1.50")), "C": (Decimal("0.25"), Decimal("2.00")), "D": (Decimal("1.00"), Decimal("1.50"))}
LEARNING_MODEL = "B"
QUALITY_NEUTRAL, QUALITY_FULL = Decimal(333), Decimal(1667)       # qualidade que vale 1 (escola 1★ cheia de materiais) e a que vale o máximo (5★ cheia) [PROV]
SELF_STUDY = Decimal("0.5")                                       # estudar sem escola nem curso, depois da fase escolar [PROV]

# 03 §11: "a fórmula deve ser parametrizada; os valores serão definidos posteriormente". `[PROV]`: um professor de nível 100 rende 5 pontos de qualidade por Trabalho; a escola 1★ cheia de
# materiais tem qualidade base 333, então quatro professores de nível 100 trabalhando 15 vezes no dia quase dobram a qualidade do dia seguinte.
TEACHER_BASE_PER_WORK = Decimal(5)
TEACHER_SKILL_HALF = Decimal(100)
TEACHER_SPECIALIZATION_BONUS = Decimal("0.01")

SOURCE = "03 REVIEW; valores [PROV]"


def provisional_table():
    from companies.params import ProvisionalRow
    src = "GD 2026-12-27 (parte 4) [PROV]"
    return [ProvisionalRow("schools", "school_phase_days", str(SCHOOL_PHASE_DAYS), "duração da fase escolar", "03 §16; 4.10", status="GD"),
            ProvisionalRow("schools", "learning_model", LEARNING_MODEL, "modelo do efeito da qualidade", "4.4", status="GD"),
            *(ProvisionalRow("schools", f"learning_models.{k}", f"{a}..{b}", "multiplicador mínimo e máximo", "4.4", status="GD") for k, (a, b) in LEARNING_MODELS.items()),
            ProvisionalRow("schools", "quality_points", f"{QUALITY_NEUTRAL}; {QUALITY_FULL}", "qualidade neutra e plena", src), ProvisionalRow("schools", "self_study", str(SELF_STUDY), "estudo sem escola nem curso", src),
            ProvisionalRow("schools", "expansion_quality_share", str(QUALITY_SHARE), "qualidade média mínima, sobre o potencial da estrela", src), ProvisionalRow("schools", "expansion_deadline_days", str(EXPANSION_DEADLINE_DAYS), "prazo da Construtora", src),
            ProvisionalRow("schools", "tuition_cap", str(TUITION_CAP_CENTS), f"teto legal da mensalidade; faixa {TUITION_CAP_RANGE}", src),
            ProvisionalRow("schools", "course_days", str(COURSE_DAYS), "duração dos cursos", "03 §19"),
            *(ProvisionalRow("schools", f"course_price.{k}", str(v), "centavos, até o Prefeito decidir", src) for k, v in COURSE_PRICE_CENTS.items()),
            ProvisionalRow("schools", "course_price_law", f"{COURSE_PRICE_FLOOR_CENTS} {COURSE_PRICE_FLOOR_RANGE}; {COURSE_PRICE_CEILING_CENTS} {COURSE_PRICE_CEILING_RANGE}", "piso e teto da lei, com as faixas", src)]
