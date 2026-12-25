"""
D-07 e D-08: números e fórmulas de combate PROPOSTOS sobre a estrutura do `19` (§19.16-19.35, 19.42). Funções puras; a sorte vem só da semente.

  Poder Humano       N × média de f(Físico) × (1 + B·e/(e+K))        f(F) = 100 · 2F/(F+100): um veterano extremo vale no máximo 2 combatentes de Físico 100 (19.20)
  Poder Operacional  Humano × cobertura de armas × cobertura de armaduras × QoL (só milícia) × prontidão (só Exército)
  dia                x = ln(milícia/Exército) + sorte N(0, σ);  vantagem a = tanh(k·x) ∈ (−1, 1);  Controle += 100·a (nunca abaixo de 0)
  baixas             fração de cada lado = b + g·max(0, −vantagem do lado); cada kit evita uma, até metade delas
  objetivo           alvo = 50·D pontos em no máximo D dias; D = 3 a 10 conforme a arrecadação de 30 dias do local; sede do governo: alvo × 1,5
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace
from typing import Any, Dict, List

PARAMS = {"physical_half": 100.0, "spec_bonus": 0.5, "spec_half": 50.0, "coverage_floor": 0.0, "sigma": 0.35, "slope": 0.9, "control_per_day": 100.0, "casualty_base": 0.03, "casualty_slope": 0.22,
          "kit_share": 0.5, "target_per_day": 50.0, "capital_factor": 1.5, "min_days": 3, "max_days": 10, "revenue_scale_cents": 1_000_000, "readiness_loss_per_day": 0.05, "readiness_floor": 0.5,
          "hospital_hours_min": 6, "hospital_hours_max": 24, "soldier_suppression": 3.0, "suppression_per_day": 40.0}
PRICE = {"militia": (65, 55, 115), "army": (70, 60, 120)}                  # reais por arma, armadura e kit (22, preços-base)


@dataclass(frozen=True)
class Side:
    people: int
    physical: float
    spec: float = 0.0
    weapons: float = 1.0                         # por combatente
    armor: float = 1.0
    kits: int = 0
    factor: float = 1.0                          # milícia: QoL; Exército: prontidão


def qol_factor(qol: float) -> float:
    """19.42, já aprovado."""
    return 1.0 if qol >= 1 else 2.0 - qol


def fitness(physical: float, p: Dict[str, float]) -> float:
    return 100.0 * 2 * physical / (physical + p["physical_half"]) if physical > 0 else 0.0


def power(s: Side, people: float, p: Dict[str, float]) -> float:
    if people <= 0:
        return 0.0
    human = people * fitness(s.physical, p) * (1 + p["spec_bonus"] * s.spec / (s.spec + p["spec_half"]))
    floor = p["coverage_floor"]
    cover = lambda have: floor + (1 - floor) * min(have * s.people / people, 1.0)
    return human * cover(s.weapons) * cover(s.armor) * s.factor


def duration(revenue_30d_cents: int, p: Dict[str, float]) -> int:
    return int(min(p["max_days"], max(p["min_days"], round(3 + 2 * math.log10(1 + revenue_30d_cents / p["revenue_scale_cents"])))))


def fight(militia: Side, army: Side, days: int, capital: bool, rng: random.Random, p: Dict[str, float]) -> Dict[str, Any]:
    target = p["target_per_day"] * days * (p["capital_factor"] if capital else 1)
    m, e, control, kits_m, kits_e, hurt_m, hurt_e, ready = float(militia.people), float(army.people), 0.0, militia.kits, army.kits, 0, 0, 1.0
    for day in range(1, days + 1):
        pm, pe = power(militia, m, p), power(army, e, p) * ready
        if pm <= 0:
            return dict(win=False, day=day, hurt_m=hurt_m, hurt_e=hurt_e, control=control, target=target)
        a = 1.0 if pe <= 0 else math.tanh(p["slope"] * (math.log(pm / pe) + rng.gauss(0, p["sigma"])))
        control = max(0.0, control + p["control_per_day"] * a)
        down_m, down_e = int(m * (p["casualty_base"] + p["casualty_slope"] * max(0.0, -a)) + rng.random()), int(e * (p["casualty_base"] + p["casualty_slope"] * max(0.0, a)) + rng.random())
        saved_m, saved_e = min(kits_m, int(down_m * p["kit_share"])), min(kits_e, int(down_e * p["kit_share"]))
        kits_m, kits_e, down_m, down_e = kits_m - saved_m, kits_e - saved_e, down_m - saved_m, down_e - saved_e
        m, e, hurt_m, hurt_e, ready = m - down_m, e - down_e, hurt_m + down_m, hurt_e + down_e, max(p["readiness_floor"], ready - p["readiness_loss_per_day"])
        if control >= target:
            return dict(win=True, day=day, hurt_m=hurt_m, hurt_e=hurt_e, control=control, target=target)
    return dict(win=False, day=days, hurt_m=hurt_m, hurt_e=hurt_e, control=control, target=target)


def equipment_cost(s: Side, who: str) -> int:
    w, a, k = PRICE[who]
    return int(s.people * (min(s.weapons, 1) * w + min(s.armor, 1) * a) + s.kits * k)


def trials(militia: Side, army: Side, *, revenue_cents: int, capital: bool = False, n: int = 20_000, seed: int = 1, p: Dict[str, float] = PARAMS) -> Dict[str, Any]:
    rng, days = random.Random(seed), duration(revenue_cents, p)
    rows = [fight(militia, army, days, capital, rng, p) for _ in range(n)]
    wins = [r for r in rows if r["win"]]
    mean = lambda key, rs: round(sum(r[key] for r in rs) / len(rs), 2) if rs else None
    return {"n": n, "seed": seed, "max_days": days, "militia_win": round(len(wins) / n, 4), "mean_day_of_victory": mean("day", wins), "militia_hospitalized": round(mean("hurt_m", rows) / militia.people, 3),
            "army_hospitalized": round(mean("hurt_e", rows) / max(1, army.people), 3), "militia_equipment_reais": equipment_cost(militia, "militia"), "army_equipment_reais": equipment_cost(army, "army"),
            "power_ratio": round(power(militia, militia.people, p) / max(1e-9, power(army, army.people, p)), 2)}


SOLDIER, CIVIL = dict(physical=100, spec=50), dict(physical=40, spec=5)
CITY, CAPITAL = 5_000_000, 50_000_000                       # arrecadação de 30 dias: R$ 50 mil e R$ 500 mil

SCENARIOS: Dict[str, Dict[str, Any]] = {                    # 19.46
    "qol_alta": dict(militia=Side(40, **CIVIL, factor=qol_factor(1.2)), army=Side(20, **SOLDIER), revenue_cents=CITY),
    "qol_baixa": dict(militia=Side(40, **CIVIL, factor=qol_factor(0.3)), army=Side(20, **SOLDIER), revenue_cents=CITY),
    "exercito_pequeno_treinado": dict(militia=Side(30, **CIVIL), army=Side(15, physical=150, spec=150, kits=10), revenue_cents=CITY),
    "exercito_grande_mal_financiado": dict(militia=Side(40, **CIVIL, kits=10), army=Side(60, physical=60, spec=10, weapons=0.5, armor=0.4, factor=0.7), revenue_cents=CITY),
    "milicia_grande_pobre": dict(militia=Side(120, **CIVIL, weapons=0.4, armor=0.3), army=Side(25, **SOLDIER), revenue_cents=CITY),
    "milicia_pequena_rica": dict(militia=Side(12, physical=90, spec=40, kits=12), army=Side(25, **SOLDIER), revenue_cents=CITY),
    "equilibrio": dict(militia=Side(50, **SOLDIER), army=Side(50, **SOLDIER), revenue_cents=CITY),
    "superioridade_2x": dict(militia=Side(100, **SOLDIER), army=Side(50, **SOLDIER), revenue_cents=CITY),
    "deposicao_governo_normal": dict(militia=Side(100, **CIVIL, factor=qol_factor(0.8)), army=Side(60, **SOLDIER, kits=20), revenue_cents=CAPITAL, capital=True),
    "deposicao_governo_negligente": dict(militia=Side(200, **CIVIL, factor=qol_factor(0.3), kits=20), army=Side(50, physical=70, spec=20, weapons=0.8, armor=0.8), revenue_cents=CAPITAL, capital=True),
    "veterano_extremo": dict(militia=Side(20, physical=100_000, spec=100_000), army=Side(50, **SOLDIER), revenue_cents=CITY),
}


def peaceful(people: int, soldiers: int, days: int, p: Dict[str, float] = PARAMS) -> Dict[str, Any]:
    """19.17: barra de Supressão começa em 50; chega a 0 = sucesso, a 100 = reprimida, prazo = fracasso. Cada militar presente pesa `soldier_suppression` manifestantes."""
    bar, force = 50.0, soldiers * p["soldier_suppression"]
    for day in range(1, days + 1):
        bar += p["suppression_per_day"] * (force - people) / (force + people)
        if bar <= 0 or bar >= 100:
            return {"result": "sucesso" if bar <= 0 else "reprimida", "day": day}
    return {"result": "prazo", "day": days}


def run() -> Dict[str, Any]:
    base = {k: trials(**v) for k, v in SCENARIOS.items()}
    key = "equilibrio", "superioridade_2x", "milicia_grande_pobre", "deposicao_governo_negligente"
    sensitivity: List[Dict[str, Any]] = []
    for change in ({"sigma": 0.15}, {"sigma": 0.7}, {"slope": 0.5}, {"slope": 1.5}, {"target_per_day": 35.0}, {"target_per_day": 70.0}, {"coverage_floor": 0.25}, {"casualty_slope": 0.4}):
        p = {**PARAMS, **change}
        sensitivity.append({"change": change, **{k: trials(**SCENARIOS[k], n=5_000, p=p)["militia_win"] for k in key}})
    soldier = SCENARIOS["equilibrio"]["army"]
    curve = [{"ratio": r, "militia_win": trials(replace(soldier, people=int(50 * r)), soldier, revenue_cents=CITY, n=5_000)["militia_win"]} for r in (0.5, 0.75, 1, 1.25, 1.5, 2, 3)]
    return {"parameters": PARAMS, "scenarios": base, "sensitivity": sensitivity, "win_by_ratio": curve,
            "peaceful": [{"people": a, "soldiers": b, "days": 5, **peaceful(a, b, 5)} for a, b in ((60, 0), (60, 5), (60, 15), (60, 20), (60, 40), (200, 40))]}
