"""
Modelo de Reinforcement Learning do primeiro Bot Test (21 §21.18-21.19, §21.26): Q-função LINEAR, compartilhada pela população e condicionada ao objetivo.

  Q(s, a, objetivo) = v·φ(s) + v[objetivo]·φ(s)  +  w[a]·φ(s) + w[objetivo/a]·φ(s) + w[alvo de a]·ψ(alvo)
                      valor da SITUAÇÃO (igual p/ todas)   vantagem da AÇÃO naquela situação

A primeira parte não muda a escolha: serve para a ação não levar o crédito (nem a culpa) do estado em que foi usada. Sem ela, o que o Bot já tentou em tempos bons parecia ótimo para sempre, e no
hospital toda ação conhecida parecia pior do que uma nunca tentada.

É pequena de propósito: roda na CPU, sem dependência nova, é determinística, cabe num JSON versionado e cada fator de uma decisão pode ser mostrado no Dashboard.
Sem LLM (21 §21.59). Os hiperparâmetros são técnicos do agente de teste (21 §21.31), não regras do jogo.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

WEIGHT_LIMIT = 50.0                 # trava numérica contra divergência
ID_KEYS = frozenset({"bond", "government", "id", "lot", "unit", "listing", "auction", "position", "application", "contract", "proposal", "suggestion", "election", "candidate", "player",
                     "recipient", "school", "offer", "order", "buyer", "barracks", "militia", "request", "company", "starts_on", "ends_on", "name", "proposer", "counterparty", "party", "bidder", "owner", "tenant", "city",
                     "from", "to"})        # identificam alguém ou alguma coisa: o modelo compartilhado não aprende preferência por pessoa

Features = Dict[str, float]
Weights = Dict[str, Dict[str, float]]


def _money(cents: Any) -> float:
    c = float(cents or 0)
    return math.copysign(min(1.0, math.log10(1 + abs(c)) / 10), c)


def state_features(obs: Mapping[str, Any]) -> Features:
    """φ(s): só a observação do Bot, em escala parecida ([0, 1])."""
    f: Features = {"bias": 1.0}
    for key, scale in (("energy", 100), ("health", 100), ("nutrition", 100), ("burnout", 100), ("qol_current", 1)):
        f[key] = float(obs.get(key) or 0) / scale
    f["low_energy"], f["hungry"] = float(f["energy"] < 0.2), float(f["nutrition"] < 0.4)
    f["money"], f["net_worth"] = _money(obs.get("money_cents")), _money(obs.get("net_worth_cents"))
    for key in ("skill_intelligence", "skill_physical", "skill_charisma"):
        f[key] = min(1.0, math.log10(1 + float(obs.get(key) or 0)) / 3)
    for key in ("employed", "enrolled", "candidate", "in_militia", "hospitalized", "burnout_active", "health_critical"):
        f[key] = float(bool(obs.get(key)))
    f["in_office"], f["has_food"] = float(bool(obs.get("office"))), float(int(obs.get("food_units") or 0) > 0)
    for key, scale in (("companies_owned", 3), ("company_stars", 5), ("company_staff", 10), ("companies_in_default", 1), ("companies_insolvent", 1), ("companies_to_sell", 1), ("companies_to_supply", 1), ("companies_to_hire", 1), ("companies_to_choose", 1), ("orders_to_drop", 1), ("works_to_take", 1), ("hospital_short", 1), ("companies_to_trim", 1), ("offers_to_drop", 1), ("properties", 3),
                       ("contracts_active", 5), ("contracts_waiting", 1), ("army_rank", 4)):
        f[key] = min(1.0, float(obs.get(key) or 0) / scale)
    return {k: v for k, v in f.items() if v}


def target_features(target: Any) -> Features:
    """ψ(alvo): o TIPO da escolha (que empresa, cargo, produto, voto, lei) e a ordem de grandeza do dinheiro; nunca o identificador."""
    if isinstance(target, str):
        return {f"={target}": 1.0}
    if not isinstance(target, Mapping):
        return {}
    out: Features = {}
    for key, value in sorted(target.items()):
        if key in ID_KEYS:
            continue
        if isinstance(value, bool) or isinstance(value, str):
            out[f"{key}={value}"] = 1.0
        elif isinstance(value, (int, float)):
            out[f"{key}~"] = _money(value)
        elif isinstance(value, Mapping):
            out.update({f"{key}.{k}": v for k, v in target_features(value).items()})
    return out


def dot(weights: Optional[Mapping[str, float]], features: Mapping[str, float]) -> float:
    return sum(weights.get(k, 0.0) * v for k, v in features.items()) if weights else 0.0


def blocks(action: str, goal: str) -> Tuple[str, ...]:
    return "*", f"{goal}/*", action, f"{goal}/{action}"


def score(weights: Weights, goal: str, action: str, phi: Features, target: Any = None) -> float:
    return sum(dot(weights.get(b), phi) for b in blocks(action, goal)) + dot(weights.get(f"{action}>"), target_features(target))


SEEN = "#seen"                       # quantas vezes cada ação entrou no treino; guardado junto dos pesos, fora de toda nota


def preference(weights: Weights, goal: str, action: str, phi: Features, doubt: float) -> float:
    """
    A nota com que se ESCOLHE: a vantagem da ação encolhe enquanto há pouca experiência com ela (n / (n + `doubt`)). O valor da situação é igual para todas e não muda a ordem.
    Sem isto, três demissões seguidas de dias bons bastaram para um modelo novo mandar 28 de 62 empregados se demitirem na mesma hora: faltou pão no país três dias depois.
    """
    general = sum(dot(weights.get(b), phi) for b in blocks(action, goal)[:2])
    seen = weights.get(SEEN)                                  # None: modelo que não anotou (de antes, ou escrito à mão num teste)
    n = 0.0 if seen is None else seen.get(action, 0.0)
    return general + sum(dot(weights.get(b), phi) for b in blocks(action, goal)[2:]) * (n / (n + doubt) if doubt and seen is not None else 1.0)


def best_value(weights: Weights, goal: str, phi: Features, actions: Iterable[str]) -> float:
    return max((score(weights, goal, a, phi) for a in actions), default=0.0)


def update(weights: Weights, goal: str, action: str, phi: Features, target: Any, error: float, rate: float = 0.05) -> None:
    """Um passo de TD semi-gradiente, normalizado pelo tamanho do vetor (estável com qualquer número de fatores)."""
    psi = target_features(target)
    step = rate * error / (1.0 + sum(v * v for v in phi.values()) + sum(v * v for v in psi.values()))
    for name, features in (*((b, phi) for b in blocks(action, goal)), (f"{action}>", psi)):
        if features:
            block = weights.setdefault(name, {})
            for key, value in features.items():
                block[key] = max(-WEIGHT_LIMIT, min(WEIGHT_LIMIT, block.get(key, 0.0) + step * value))


def explain(weights: Weights, goal: str, action: str, phi: Features, target: Any = None, top: int = 5) -> List[Dict[str, float]]:
    """Maiores contribuições para a nota (21 §21.46: "fatores objetivos que levam à decisão")."""
    parts: Dict[str, float] = {}
    for b in blocks(action, goal)[2:]:                      # só a vantagem da ação: o valor da situação é igual para todas e não explica a escolha
        for k, v in phi.items():
            parts[k] = parts.get(k, 0.0) + (weights.get(b) or {}).get(k, 0.0) * v
    for k, v in target_features(target).items():
        parts[f"alvo:{k}"] = (weights.get(f"{action}>") or {}).get(k, 0.0) * v
    ranked = sorted(((k, v) for k, v in parts.items() if v), key=lambda kv: (-abs(kv[1]), kv[0]))[:top]
    return [{"factor": k, "contribution": round(v, 4)} for k, v in ranked]
