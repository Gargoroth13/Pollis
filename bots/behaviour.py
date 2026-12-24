"""
O que os Bots aprenderam a fazer, dia a dia (GD 2026-12-24, §7). Só lê os registros de decisão: a mesma medida serve para uma população que aprende e para o grupo de controle.

Cada taxa é "quantas vezes escolheu X" ÷ "quantas vezes podia escolher X naquela situação". None = a situação não aconteceu naquele dia (≠ 0).
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any, Callable, Dict, List

from ledger.money import competence_day_of

from .models import BotDecisionLog

HUNGRY, FULL = 40, 80

# nome → (a situação, pela observação; as ações que respondem a ela)
SITUATIONS: Dict[str, tuple] = {
    "eats_when_hungry": (lambda o: float(o["nutrition"]) < HUNGRY, ("consume",)),
    "eats_when_full": (lambda o: float(o["nutrition"]) >= FULL, ("consume",)),
    "buys_when_out_of_food": (lambda o: not int(o.get("food_units") or 0), ("buy_offer",)),
    "applies_when_unemployed": (lambda o: not o.get("employed"), ("apply_position",)),
    "works_when_employed": (lambda o: bool(o.get("employed")), ("work",)),
    "rests_in_burnout": (lambda o: bool(o.get("burnout_active")), ("leisure",)),
    "funds_when_in_default": (lambda o: int(o.get("companies_in_default") or 0) > 0, ("fund_company",)),
}


def _rate(n: int, of: int):
    return round(n / of, 4) if of else None


def entropy(counts: Counter) -> float:
    """Variedade das escolhas, 0 (sempre a mesma) a 1 (todas igualmente usadas entre as que apareceram)."""
    total = sum(counts.values())
    if len(counts) < 2:
        return 0.0
    return round(-sum(n / total * math.log(n / total) for n in counts.values()) / math.log(len(counts)), 4)


def by_day(run) -> List[Dict[str, Any]]:
    days: Dict[int, Dict[str, Any]] = defaultdict(lambda: {"could": Counter(), "did": Counter(), "actions": Counter(), "refused": 0, "repeats": 0, "exploring": 0, "reward": 0.0, "n": 0})
    last: Dict[int, tuple] = {}
    rows = BotDecisionLog.objects.filter(bot__run=run).order_by("id").values_list("bot_id", "at", "observation", "available_actions", "chosen_action", "chosen_target", "result_code", "exploration", "reward")
    for bot, at, seen, available, action, target, code, trace, reward in rows.iterator(chunk_size=2_000):
        d = days[competence_day_of(at)]
        d["n"] += 1
        d["actions"][action or "none"] += 1
        d["refused"] += code not in ("OK", "NO_ACTION", "")
        d["repeats"] += last.get(bot) == (action, str(target), code) and code != "OK"          # insistir no que acabou de ser recusado
        last[bot] = (action, str(target), code)
        d["exploring"] += (trace or {}).get("kind") == "explore"
        d["reward"] += float(reward or 0)
        for name, (when, answers) in SITUATIONS.items():
            if when(seen) and any(available.get(a) for a in answers):
                d["could"][name] += 1
                d["did"][name] += action in answers
    return [{"day": i, "decisions": d["n"], **{k: _rate(d["did"][k], d["could"][k]) for k in SITUATIONS}, "refused_share": _rate(d["refused"], d["n"]), "repeated_refusals": _rate(d["repeats"], d["n"]),
             "exploring_share": _rate(d["exploring"], d["n"]), "mean_reward": round(d["reward"] / d["n"], 5), "variety": entropy(d["actions"]), "top_actions": dict(d["actions"].most_common(8))}
            for i, (_, d) in enumerate(sorted(days.items()))]
