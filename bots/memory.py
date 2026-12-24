"""
Memória individual (21 §21.26-21.28, §21.34-21.38): compacta e orientada a decisões. Por ação: quantas vezes, quantas deram certo, média móvel do reward, primeiro
contato e primeiro acerto; e as últimas experiências marcantes. Os parâmetros individuais (plasticidade, retenção, exploração, persistência) saem da
personalidade com uma variação sorteada pela seed do Bot (21 §21.27).
"""
from __future__ import annotations

import random
from typing import Any, Dict, Mapping, Optional

from .actions import SYSTEM_OF, system_of
from .constants import Personality

MAX_NOTES = 20
# (exploração, plasticidade, retenção, persistência): tradução das escalas de 21 §21.7-21.16, §21.25 e §21.27. Parâmetros técnicos do agente.
TRAITS: Dict[Personality, tuple] = {
    Personality.CONSERVATIVE: (0.08, 0.20, 0.99, 0.6), Personality.OPTIMIZER: (0.12, 0.40, 0.99, 0.4), Personality.CASUAL: (0.20, 0.25, 0.97, 0.3),
    Personality.SOCIAL: (0.28, 0.35, 0.97, 0.3), Personality.EXPLORER: (0.40, 0.45, 0.97, 0.1), Personality.CHAOTIC: (0.50, 0.45, 0.90, 0.0),
    Personality.ADVERSARIAL: (0.60, 0.50, 0.99, 0.1),
}
DISCOVERED, UNDERSTOOD, MASTERED, UNKNOWN = "discovered", "understood", "mastered", "unknown"
UNDERSTOOD_USES, MASTERED_USES = 3, 10


def new_memory(personality: str, rng: random.Random) -> Dict[str, Any]:
    exploration, plasticity, retention, persistence = TRAITS[Personality(personality)]

    def vary(x: float) -> float:
        return round(min(0.995, x * rng.uniform(0.8, 1.2)), 4)

    return {"traits": {"exploration": vary(exploration), "plasticity": vary(plasticity), "retention": min(0.999, retention), "persistence": vary(persistence)},
            "actions": {}, "notes": [], "last_action": None}


def seen(memory: Dict[str, Any], available: Mapping[str, int], at: int) -> None:
    """Primeiro CONTATO com cada sistema: o momento em que alguma ação dele esteve disponível (21 §21.38). Separa falta de oportunidade de falta de descoberta."""
    contact = memory.setdefault("contact", {})
    for action, ok in available.items():
        if ok:
            contact.setdefault(system_of(action), at)


def record(memory: Dict[str, Any], action: Optional[str], ok: bool, value: float, at: int) -> None:
    """Uma experiência vivida. A média esquece conforme a plasticidade; o resto dos hábitos desbota conforme a retenção."""
    if not action:
        return
    traits, entries = memory["traits"], memory["actions"]
    for other in entries.values():
        other["mean"] = round(other["mean"] * traits["retention"], 5)
    e = entries.setdefault(action, {"n": 0, "ok": 0, "mean": 0.0, "first": at, "first_ok": None})
    e["n"] += 1
    e["ok"] += int(ok)
    e["last"] = at
    if ok and e["first_ok"] is None:
        e["first_ok"] = at
    if ok and e["ok"] == UNDERSTOOD_USES:
        e["consistent"] = at
    e["mean"] = round(e["mean"] + traits["plasticity"] * (value - e["mean"]), 5)
    memory["last_action"] = action
    if abs(value) >= 0.5:
        memory["notes"] = (memory["notes"] + [{"at": at, "action": action, "ok": ok, "reward": round(value, 3)}])[-MAX_NOTES:]


def bias(memory: Mapping[str, Any], action: str) -> float:
    """O que ESTE Bot aprendeu a mais sobre a ação, somado à nota do modelo compartilhado; inclui a persistência na estratégia atual."""
    e = memory["actions"].get(action)
    value = 0.0 if e is None else e["mean"] * min(1.0, e["n"] / 5)
    return value + (0.1 * memory["traits"]["persistence"] if action == memory.get("last_action") else 0.0)


def level_of(uses: int, successes: int) -> str:
    """Categorias OPERACIONAIS de 21 §21.35, pelo comportamento observado."""
    if uses == 0:
        return UNKNOWN
    if uses >= MASTERED_USES and successes / uses >= 0.8:
        return MASTERED
    if successes >= UNDERSTOOD_USES and successes / uses >= 0.5:
        return UNDERSTOOD
    return DISCOVERED


def knowledge(memory: Mapping[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Conhecimento por sistema (21 §21.34-21.38)."""
    out: Dict[str, Dict[str, Any]] = {}
    for system in sorted(set(SYSTEM_OF.values())):
        rows = [e for a, e in memory.get("actions", {}).items() if system_of(a) == system]
        uses, ok = sum(e["n"] for e in rows), sum(e["ok"] for e in rows)
        out[system] = {"level": level_of(uses, ok), "uses": uses, "successes": ok, "contact_at": memory.get("contact", {}).get(system),
                       "first_use_at": min((e["first"] for e in rows), default=None),
                       "first_success_at": min((e["first_ok"] for e in rows if e["first_ok"] is not None), default=None),
                       "consistent_at": min((e["consistent"] for e in rows if e.get("consistent") is not None), default=None)}
    return out
