"""
Parâmetros de `19 — Militar`. As estruturas são do design; os números marcados [PROV] vêm de `design/19a`, cujo uso provisório o GD autorizou no mandato de 2026-12-27 (D-07 e D-08).
"""
from __future__ import annotations

from decimal import Decimal
from typing import Dict, List

from companies.params import ProvisionalRow

from .constants import Facility, Rank

DAY = 86_400
VACANCY_PAY_DAYS = 7                                                                  # GD 2026-12-27 (D-18b): soldos em caixa exigidos para abrir vagas
MIN_SERVICE_SECONDS = 30 * DAY                                                        # 19.1.3: antes disso não é mobilizado
RANK_MULTIPLIER: Dict[Rank, int] = {Rank.SOLDIER: 1, Rank.CAPTAIN: 2, Rank.GENERAL: 4, Rank.MARSHAL: 6}        # 19.1 [PROV]; não são leis

# --- organização da milícia (19a §3) [PROV] ---
MILITIA_FOUNDING_COST_CENTS = 500_000                                                 # 19.7.1: 100 dias de salário mínimo
FACILITY: Dict[Facility, Dict[int, int]] = {
    Facility.HQ: {1: 10, 2: 25, 3: 60, 4: 150, 5: 400},                               # membros
    Facility.ARSENAL: {1: 50, 2: 150, 3: 400, 4: 1_000, 5: 2_500},                    # unidades guardadas
    Facility.LOGISTICS: {1: 0, 2: 10, 3: 20, 4: 30, 5: 40},                           # % a menos no tempo de deslocamento até a ação
}
FACILITY_COST_CENTS: Dict[int, int] = {2: 250_000, 3: 1_000_000, 4: 4_000_000, 5: 16_000_000}
MAX_FACILITY = 5
REQUISITION_DAYS = 3                                                                  # requisição sem resposta expira e devolve o dinheiro
DELIVERY_SECONDS = DAY                                                                # 19.11: "existe um tempo de entrega"

# --- mobilização ---
MIN_HEALTH = Decimal(60)                                                              # 19.4
# 19.3 [PROV]: o Capitão mobiliza a própria cidade; o General, o Estado; o Marechal, o país. O tempo de viagem é o normal do mapa.

# --- a ação (19a §2) ---
REVENUE_WINDOW_DAYS = 30                                                              # 19.15
REVENUE_SCALE_CENTS = 1_000_000
DURATION_DAYS = (3, 10)
TARGET_PER_DAY = Decimal(50)
SEAT_FACTOR = Decimal("1.5")                                                          # Sede do Governo (19.35)
COOLDOWN_SECONDS = 7 * DAY
SUPPRESSION_START, SUPPRESSION_LIMIT = Decimal(50), Decimal(100)
SUPPRESSION_PER_DAY, SOLDIER_SUPPRESSION = Decimal(40), 3

# --- combate (19a §1) ---
PHYSICAL_HALF, SPEC_BONUS, SPEC_HALF = Decimal(100), Decimal("0.5"), Decimal(50)
LUCK, ADVANTAGE_SLOPE, CONTROL_PER_DAY = Decimal("0.35"), Decimal("0.9"), Decimal(100)
CASUALTY_BASE, CASUALTY_SLOPE, KIT_SHARE = Decimal("0.03"), Decimal("0.22"), Decimal("0.5")
HOSPITAL_HOURS = (6, 24)
READINESS_LOSS_PER_DAY, READINESS_FLOOR, READINESS_RECOVERY_PER_DAY = Decimal("0.05"), Decimal("0.50"), Decimal("0.02")
DECISIVE_SHARE = Decimal("0.5")                                                       # vitória até a metade do prazo é "decisiva" (19.39: só o rótulo)

# --- treinamento (19a §3) ---
TRAINING_REFERENCE_CENTS = Decimal(2_500)                                             # R$ 25 por militar e dia
TRAINING_EFFICIENCY = (Decimal("0.5"), Decimal("1.5"))
INVESTMENT_WINDOW_DAYS = 30
SPECIALIZATION_KEY = "military"                                                       # 19.1.2: Especialização Militar, do sistema geral

# O que cada combatente leva (19a §3: um de cada). Milícia e Exército usam produtos distintos (19.6, 19.10).
MILITIA_KIT = {"weapon": "improvised_weapons", "armor": "improvised_armor", "kit": "militia_medical_kit"}
ARMY_KIT = {"weapon": "military_weapons", "armor": "military_armor", "kit": "military_medical_kits"}


def provisional_table() -> List[ProvisionalRow]:
    source = "design/19a; GD 2026-12-27 [PROV]"
    rows = [ProvisionalRow("military", "vacancy_pay_days", str(VACANCY_PAY_DAYS), "dias de soldo de toda a tropa, com as vagas, cobertos pelo caixa livre da União", "19 §19.1.1; GD 2026-12-27"),
            ProvisionalRow("military", "min_service_days", "30", "elegibilidade para mobilização", "19 §19.1.3", status="GD")]
    rows += [ProvisionalRow("military", f"rank_multiplier.{r.value}", str(m), "× salário mínimo; soldo", "19 §19.1; 11 §11.1.0") for r, m in RANK_MULTIPLIER.items()]
    rows += [ProvisionalRow("military", f"facility.{f.value}", ",".join(f"{n}:{v}" for n, v in levels.items()), {"hq": "membros", "arsenal": "unidades guardadas", "logistics": "% a menos de viagem"}[f.value], source)
             for f, levels in FACILITY.items()]
    rows += [ProvisionalRow("military", key, str(value), note, source) for key, value, note in (
        ("militia_founding_cost_cents", MILITIA_FOUNDING_COST_CENTS, "19.7.1, vai ao sumidouro"), ("facility_cost_cents", FACILITY_COST_CENTS, "19.8, do banco da milícia ao sumidouro"),
        ("requisition_days", REQUISITION_DAYS, "prazo da Requisição Especial aberta"), ("delivery_seconds", DELIVERY_SECONDS, "entrega da Requisição Especial"), ("min_health", MIN_HEALTH, "Saúde para mobilizar"),
        ("duration_days", DURATION_DAYS, "prazo da ação: 3 + 2·log10(1 + arrecadação ÷ R$ 10 mil)"), ("target_per_day", TARGET_PER_DAY, "pontos de Controle por dia de prazo"), ("seat_factor", SEAT_FACTOR, "alvo na Sede do Governo"),
        ("cooldown_seconds", COOLDOWN_SECONDS, "descanso da milícia depois de uma ação"), ("suppression", (SUPPRESSION_START, SUPPRESSION_PER_DAY, SOLDIER_SUPPRESSION), "início, pontos por dia, peso do militar"),
        ("physical_half", PHYSICAL_HALF, "f(F) = 100·2F/(F+100)"), ("specialization", (SPEC_BONUS, SPEC_HALF), "até +50%"), ("luck", LUCK, "desvio da sorte"), ("advantage_slope", ADVANTAGE_SLOPE, "tanh(0,9·x)"),
        ("control_per_day", CONTROL_PER_DAY, "Controle por dia de vantagem total"), ("casualties", (CASUALTY_BASE, CASUALTY_SLOPE, KIT_SHARE), "base, inclinação, parte que os kits evitam"), ("hospital_hours", HOSPITAL_HOURS, "pela desvantagem do dia"),
        ("readiness", (READINESS_LOSS_PER_DAY, READINESS_FLOOR, READINESS_RECOVERY_PER_DAY), "perda por dia de ação, mínimo, recuperação por dia"), ("training_reference_cents", TRAINING_REFERENCE_CENTS, "investimento por militar e dia que rende 1"),
        ("training_efficiency", TRAINING_EFFICIENCY, "faixa"))]
    return rows
