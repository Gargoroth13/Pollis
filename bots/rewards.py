"""
Reward (21 §21.22-21.24): calculado DEPOIS da ação, comparando a observação anterior com a seguinte. Duas partes, como pede o documento: o progresso do objetivo e o
comportamento da personalidade, cada um com a sua composição de pesos (21 §21.22: "configuráveis por personalidade e objetivo").

Os componentes saem só da observação do próprio Bot e da memória dele. Os pesos são parâmetros TÉCNICOS do agente de teste: traduzem as escalas em palavras do
documento ("muito alto", "alto", "médio", ...) e não mudam nada no jogo.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Mapping

from core.breakdown import Calc
from . import tuning
from .actions import SOCIAL_ACTIONS, system_of
from .constants import Goal, Personality

VERY_HIGH, HIGH, MEDIUM, LOW = 1.0, 0.6, 0.35, 0.15            # tradução das escalas de 21 §21.7-21.16

COMPONENTS = ("wealth", "qol", "survival", "stability", "skills", "career", "companies", "stars", "staff", "education", "properties", "politics", "contracts",
              "social", "military", "novelty", "variety", "failure")

GOAL_WEIGHTS: Dict[Goal, Dict[str, float]] = {
    Goal.WEALTH: {"wealth": VERY_HIGH, "career": MEDIUM, "properties": LOW},
    Goal.PRESIDENCY: {"politics": VERY_HIGH, "skills": MEDIUM, "education": MEDIUM, "wealth": LOW},
    Goal.COMPANIES: {"companies": VERY_HIGH, "stars": VERY_HIGH, "staff": HIGH, "wealth": HIGH},
    Goal.CAREER: {"skills": VERY_HIGH, "career": VERY_HIGH, "education": HIGH, "wealth": MEDIUM},
    Goal.MILITARY: {"military": VERY_HIGH, "skills": HIGH, "wealth": LOW},
    Goal.EDUCATION: {"education": VERY_HIGH, "skills": VERY_HIGH},
    Goal.PROPERTIES: {"properties": VERY_HIGH, "wealth": HIGH},
    Goal.ORGANIZATIONS: {"social": VERY_HIGH, "contracts": HIGH, "military": HIGH, "wealth": LOW},
    Goal.DISCOVERY: {"novelty": VERY_HIGH, "variety": MEDIUM, "wealth": LOW},
}
PERSONALITY_WEIGHTS: Dict[Personality, Dict[str, float]] = {
    Personality.CASUAL: {"qol": MEDIUM, "survival": MEDIUM, "wealth": LOW, "failure": LOW},
    Personality.OPTIMIZER: {"wealth": HIGH, "skills": LOW, "survival": MEDIUM, "failure": HIGH},
    Personality.CONSERVATIVE: {"stability": VERY_HIGH, "survival": VERY_HIGH, "wealth": HIGH, "qol": HIGH, "failure": MEDIUM},
    Personality.EXPLORER: {"novelty": VERY_HIGH, "variety": HIGH, "survival": MEDIUM, "wealth": LOW},
    Personality.CHAOTIC: {"novelty": HIGH, "variety": VERY_HIGH, "wealth": LOW, "survival": LOW},
    Personality.SOCIAL: {"social": VERY_HIGH, "contracts": HIGH, "survival": MEDIUM, "wealth": LOW},
    Personality.ADVERSARIAL: {"novelty": VERY_HIGH, "variety": HIGH, "wealth": HIGH, "survival": LOW},
}
GOAL_SHARE, PERSONALITY_SHARE = 0.6, 0.4
SKILLS = ("skill_intelligence", "skill_physical", "skill_charisma")
SKILL_SCALE, SKILL_HALF = 4.0, 30.0


def _num(obs: Mapping[str, Any], key: str) -> float:
    return float(obs.get(key) or 0)


def _signed_log(cents: float) -> float:
    """Dinheiro em escala logarítmica com sinal: R$ 10 conta para o novato e não some para o rico."""
    return math.copysign(math.log10(1 + abs(cents) / 1_000), cents) if cents else 0.0


def _step(before, after, key: str) -> float:
    return max(-1.0, min(1.0, _num(after, key) - _num(before, key)))


def _worn(used: int, half: int) -> float:
    """O que se repete satisfaz cada vez menos: sem isto, agir por agir rendia o mesmo para sempre (10 mil trocas de substituto em 90 dias)."""
    return math.sqrt(1 + used / half) if tuning.get("purpose") > 0 else 1.0


def components(before: Mapping[str, Any], action: str, ok: bool, after: Mapping[str, Any], memory: Mapping[str, Any]) -> Dict[str, float]:
    """Cada componente em [-1, 1] aproximadamente. `memory` é a do próprio Bot, como estava antes da ação."""
    used = int((memory.get("actions", {}).get(action) or {}).get("n", 0)) if action else 0
    wealth = _signed_log(_num(after, "net_worth_cents") - _num(before, "net_worth_cents")) / 3
    total = lambda obs: sum(_num(obs, k) for k in SKILLS)                                                                     # noqa: E731
    # Ganho RELATIVO ao que já se sabe: 3 pontos valem muito para quem tem 0 e quase nada para quem tem 500. Em pontos absolutos, cada Estudar rendia o máximo para sempre, e
    # quatro em cada dez decisões eram Estudar.
    skills = SKILL_SCALE * (math.log(SKILL_HALF + max(0.0, total(after))) - math.log(SKILL_HALF + max(0.0, total(before))))
    distress = _step(before, after, "companies_in_default") + 2 * _step(before, after, "companies_insolvent")
    vital = min(_num(after, "health"), _num(after, "nutrition")) / 100
    office = float(bool(after.get("office"))) - float(bool(before.get("office")))
    out = {
        "wealth": wealth, "qol": 5 * (_num(after, "qol_current") - _num(before, "qol_current")),
        "survival": -1.0 if after.get("hospitalized") else min(0.0, (vital - 0.5) * 2),
        "stability": -distress + min(0.0, wealth), "skills": math.tanh(skills), "career": float(bool(after.get("employed"))) - float(bool(before.get("employed"))),
        "companies": _step(before, after, "companies_owned"), "stars": _step(before, after, "company_stars"), "staff": _step(before, after, "company_staff"),
        "education": 0.3 / math.sqrt(1 + used / 10) if (ok and action == "study") else 0.0, "properties": _step(before, after, "properties"),
        "politics": 2 * office + 0.5 * max(0.0, float(bool(after.get("candidate"))) - float(bool(before.get("candidate")))) + 0.2 / _worn(used, 5) * (ok and system_of(action) in ("politics", "legislation")),
        "contracts": _step(before, after, "contracts_active"), "social": 0.5 / math.sqrt(1 + used / 3) if (ok and action in SOCIAL_ACTIONS) else 0.0,
        "military": float(bool(after.get("army_rank"))) - float(bool(before.get("army_rank"))) + _step(before, after, "army_rank") * 0.5
        + 0.5 * (float(bool(after.get("in_militia"))) - float(bool(before.get("in_militia")))),
        "novelty": 1 / math.sqrt(1 + used) if ok else 0.0, "variety": 0.3 / _worn(used, 20) if (ok and action and action != memory.get("last_action")) else 0.0,
        "failure": 0.0 if (ok or not action) else -0.3,
    }
    return {k: max(-2.0, min(2.0, float(v))) for k, v in out.items()}


def reward(personality: str, goal: str, parts: Mapping[str, float]):
    """Soma ponderada, com o detalhamento (CLAUDE.md §6). Devolve um `Explained`: `.value` é o reward e os fatores são as contribuições."""
    g, p = GOAL_WEIGHTS[Goal(goal)], PERSONALITY_WEIGHTS[Personality(personality)]
    contributions = {}
    for name in COMPONENTS:
        weight = GOAL_SHARE * g.get(name, 0.0) + PERSONALITY_SHARE * (p.get(name, 0.0) + (tuning.get("survival") if name == "survival" else 0.0))
        if weight and parts[name]:
            contributions[name] = round(weight * parts[name], 6)
    calc = Calc("base", 0)
    for name, value in contributions.items():
        calc.add(name, str(value))
    return calc.result()
