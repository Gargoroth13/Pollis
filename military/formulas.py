"""
Fórmulas do conflito (design/19 §19.20-19.27 e 19.42; números de `19a`, provisórios por mandato do GD de 2026-12-27). Só contas: nada lê nem escreve o banco.

  Poder Humano       N × média de f(Físico) × (1 + B·e/(e+K))        f(F) = 100 · 2F/(F+100): um veterano extremo vale no máximo dois combatentes de Físico 100 (19.20)
  Poder Operacional  Humano × cobertura de armas × cobertura de armaduras × QoL nacional (só milícia) × prontidão (só Exército)
  dia                x = ln(milícia ÷ Exército) + sorte N(0, σ);  vantagem a = tanh(k·x) ∈ (−1, 1);  Controle += 100·a, nunca abaixo de 0
  baixas             fração de cada lado = 3% + 22% × desvantagem; cada kit evita uma, até metade delas
  Supressão          começa em 50; por dia anda até 40 pontos conforme (3 × militares − manifestantes) ÷ (3 × militares + manifestantes)

A sorte sai de uma semente registrada: a auditoria refaz a conta do dia e chega ao mesmo resultado.
"""
from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Dict, List, Optional

from core.breakdown import Calc, Explained

from . import params

_Q = Decimal("0.000001")
D = Decimal


def dec(x: float) -> Decimal:
    return D(repr(float(x))).quantize(_Q)


@dataclass(frozen=True)
class Side:
    """Quem está presente de um lado, com o que cada um trouxe."""
    physical: List[Decimal]
    specialization: List[Decimal]
    weapons: int = 0
    armor: int = 0

    @property
    def people(self) -> int:
        return len(self.physical)


def _mean(values: List[Decimal]) -> Decimal:
    return (sum(values, D(0)) / len(values)).quantize(_Q) if values else D(0)


def fitness(physical: Decimal) -> Decimal:
    return (D(200) * physical / (physical + params.PHYSICAL_HALF)).quantize(_Q) if physical > 0 else D(0)


def qol_multiplier(qol: Optional[Decimal]) -> Explained:
    """19.42: 1 + (1 − QoL) quando a QoL nacional está abaixo de 1; sem medida nenhuma, 1."""
    if qol is None:
        return Calc("national_qol_unavailable", 1).result()
    return Calc("neutral", 1).add("national_qol_shortfall", max(D(0), 1 - qol)).result()


def operational_power(side: Side, *, qol: Optional[Decimal] = None, readiness: Optional[Decimal] = None) -> Explained:
    """O poder de um lado, com cada fator. `qol` só para a milícia; `readiness` (0 a 1) só para o Exército."""
    n = side.people
    spec = _mean(side.specialization)
    calc = Calc("combatants", n).mul("average_fitness", _mean([fitness(p) for p in side.physical]))
    calc.mul("military_specialization", 1 + params.SPEC_BONUS * (spec / (spec + params.SPEC_HALF)).quantize(_Q))
    calc.mul("weapon_coverage", (min(D(side.weapons) / n, D(1)) if n else D(0)).quantize(_Q)).mul("armor_coverage", (min(D(side.armor) / n, D(1)) if n else D(0)).quantize(_Q))
    if readiness is not None:
        calc.mul("army_readiness", readiness)
    else:
        factor = qol_multiplier(qol)
        calc.mul("national_qol", factor.value, detail=factor)
    return calc.result()


def dice(seed: str) -> random.Random:
    return random.Random(int(hashlib.sha256(seed.encode()).hexdigest(), 16))


def advantage(militia: Decimal, army: Decimal, rng: random.Random) -> Dict[str, Decimal]:
    """Vantagem da milícia no dia, de −1 a 1. Quem não tem poder nenhum perde para quem tem algum; sem ninguém dos dois lados, nada anda."""
    luck = dec(rng.gauss(0, float(params.LUCK)))
    if militia <= 0 or army <= 0:
        return {"luck": luck, "advantage": D(0) if militia <= 0 and army <= 0 else D(1) if army <= 0 else D(-1)}
    return {"luck": luck, "advantage": dec(math.tanh(float(params.ADVANTAGE_SLOPE) * (math.log(float(militia / army)) + float(luck))))}


def casualties(people: int, against: Decimal, kits: int, rng: random.Random) -> Dict[str, int]:
    """`against`: a desvantagem do lado (0 quando ele leva vantagem). O arredondamento usa a sorte do dia, para que poucos feridos esperados não virem sempre zero."""
    hurt = min(people, int(float(people * (params.CASUALTY_BASE + params.CASUALTY_SLOPE * max(D(0), against))) + rng.random()))
    saved = min(kits, int(hurt * params.KIT_SHARE))
    return {"wounded": hurt, "treated": saved, "hospitalized": hurt - saved}


def hospital_seconds(against: Decimal) -> int:
    low, high = params.HOSPITAL_HOURS
    return int((low + (high - low) * max(D(0), against)) * 3600)


def suppression_step(protesters: int, soldiers: int) -> Decimal:
    """Quanto a barra anda no dia: positivo reprime, negativo favorece a milícia (19.17)."""
    force = params.SOLDIER_SUPPRESSION * soldiers
    if force + protesters == 0:
        return D(0)
    return (params.SUPPRESSION_PER_DAY * D(force - protesters) / D(force + protesters)).quantize(_Q)


def duration_days(revenue_cents: int) -> int:
    low, high = params.DURATION_DAYS
    return int(min(high, max(low, round(low + 2 * math.log10(1 + revenue_cents / params.REVENUE_SCALE_CENTS)))))


def target_points(days: int, seat: bool) -> Explained:
    return Calc("points_per_day", params.TARGET_PER_DAY).mul("days", days).mul("government_seat", params.SEAT_FACTOR if seat else 1).result()


def training_efficiency(invested_per_soldier_day_cents: Decimal) -> Explained:
    """19.1.2 e 19.5: o investimento do governo por militar, sobre a referência, entre 0,5 e 1,5."""
    low, high = params.TRAINING_EFFICIENCY
    return Calc("investment_per_soldier", invested_per_soldier_day_cents).mul("reference", D(1) / params.TRAINING_REFERENCE_CENTS).floor("minimum_efficiency", low).cap("maximum_efficiency", high).result()


def public(row: Any) -> Any:
    return row.to_dict() if isinstance(row, Explained) else row
