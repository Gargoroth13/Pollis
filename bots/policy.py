"""
Política de decisão: contrato (`Policy`), a política-base uniforme (infraestrutura, sem estratégia) e a política HÍBRIDA de RL (P1.19, 21 §21.19):
máscara do Action Registry → nota do modelo compartilhado → memória individual → exploração da personalidade → alvo.

A política recebe SOMENTE a observação, a máscara, o gerador aleatório e, na híbrida, o CONTEXTO do próprio Bot (objetivo, memória e os alvos que ele vê na
interface): nunca o `Bot`, o `Player`, a seed ou dados de Admin (21 §21.17, §21.60).
"""
from __future__ import annotations

import random
from itertools import chain
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional, Protocol

from . import memory as mem, model, params, tuning, visible


@dataclass(frozen=True)
class Decision:
    action_id: str
    target: Any = None
    score: Optional[float] = None
    exploration: Dict[str, Any] = field(default_factory=dict)


class Policy(Protocol):
    model_version: str

    def decide(self, observation: Dict[str, Any], mask: Dict[str, Dict[str, Any]], rng: random.Random) -> Optional[Decision]:
        ...


class UniformMaskedPolicy:
    """Escolhe uniformemente entre as ações disponíveis que NÃO exigem alvo (as demais precisam de enumeração de alvos, que é do modelo da P1.19)."""

    model_version = params.BASELINE_MODEL_VERSION

    def decide(self, observation, mask, rng):
        options = sorted(a for a, m in mask.items() if m["available"] and not m["target_required"])
        if not options:
            return None
        chosen = rng.choice(options)
        return Decision(action_id=chosen, target=None, score=1.0 / len(options),
                        exploration={"kind": "uniform_over_mask", "options": len(options)})


# Heurística auxiliar (21 §21.59): ações que DESFAZEM algo que custou caro partem de uma nota menor e são exploradas raramente; o aprendizado pode vencer essa cautela.
CAUTION = {"set_militia_anonymity": 0.3, "lead_militia": 0.2, "list_property": 0.1, "revoke_administrator": 0.2, "end_architect_project": 0.2, "cancel_school_expansion": 0.2, "resign_office": 0.5, "leave_army": 0.3, "leave_militia": 0.3, "leave_operation": 0.3, "withdraw_operation": 0.4, "declare_operation": 0.3, "cancel_requisition": 0.2, "resign": 0.3, "break_contract": 0.3, "dismiss_employee": 0.3, "renounce_owner_pay": 0.3, "close_position": 0.2, "withdraw_application": 0.2, "withdraw_contract": 0.2,
           "withdraw_proposal": 0.2, "unlist_property": 0.1, "cancel_offer": 0.1, "cancel_order": 0.1, "cancel_public_work": 0.2, "leave_course": 0.3, "resign_school": 0.3, "dismiss_school_staff": 0.3, "withdraw_bond": 0.1, "unlist_rent": 0.1, "reject_application": 0.1, "decline_contract": 0.1}


@dataclass(frozen=True)
class Context:
    """O que o Bot sabe sobre si além do estado: objetivo, memória e um enumerador preguiçoso de alvos visíveis (só se consulta o alvo da ação preferida)."""
    goal: str
    memory: Mapping[str, Any]
    targets: Callable[[str], List[Any]]
    wants: Callable[[str], bool] = lambda action: True       # há motivo para DESFAZER algo? (`purpose.wants`)


class HybridPolicy:
    """Modelo RL compartilhado + memória individual. A máscara é lei: só ações disponíveis entram; exploração é experimentar entre as possíveis (21 §21.25)."""

    uses_context = True
    MAX_CONSULTED = 12                     # e quantas no total: hospitalizado e sem alvo nenhum, o Bot espera em vez de varrer o jogo inteiro a cada avaliação
    TARGET_TRIES = 4                       # quantas ações com alvo se consultam antes de ficar só com as que não precisam de alvo (custo de banco)

    EMPTY_SECONDS = 3 * 3_600              # quem não achou alvo para uma ação não volta a procurar por este tempo (de jogo)

    def __init__(self, weights: model.Weights, model_version: str):
        self.weights, self.model_version = weights, model_version

    def rank(self, observation, mask, ctx: Context) -> List[tuple]:
        phi = model.state_features(observation)
        rows = [(model.preference(self.weights, ctx.goal, a, phi, tuning.get("doubt")) + mem.bias(ctx.memory, a) - CAUTION.get(a, 0.0) + tuning.instinct(observation, a), a) for a, m in mask.items() if m["available"]]
        return sorted(rows, key=lambda r: (-r[0], r[1]))

    def decide(self, observation, mask, rng, ctx: Context) -> Optional[Decision]:
        ranked = self.rank(observation, mask, ctx)
        if not ranked:
            return None
        epsilon = ctx.memory["traits"]["exploration"]
        exploring = rng.random() < epsilon
        consulted: Dict[str, List[Any]] = {}
        unwanted: List[str] = []
        order = self._novel_first(ranked, ctx, rng) if exploring else [a for _, a in ranked]
        scores = {a: s for s, a in ranked}
        now, empty = int(observation.get("at") or 0), ctx.memory.setdefault("empty", {})
        left: List[str] = []                       # ainda não consultadas: só se nada mais servir (senão o Bot ficaria parado com uma ação útil logo adiante)
        for position, action in enumerate(chain(order, left)):
            target = None
            asked = tuning.instinct(observation, action) > 0
            if position and action in CAUTION and not asked:
                continue                           # só se desfaz algo por escolha (primeira da lista) ou porque a situação pede, nunca por falta de outra ação
            if action in CAUTION and not ctx.wants(action):
                unwanted.append(action)
                continue
            if mask[action]["target_required"]:
                # Ação nunca feita não tem nota ruim: num aperto, as quatro consultas iam sempre para as que nem têm alvo (candidatar-se sem eleição, distribuir lucro que não existe) e o Bot
                # com fome ia estudar sem chegar a "comprar comida". O que a situação pede (heurísticas de `tuning`) é sempre consultado.
                if position < len(order) and not asked and (len(consulted) >= self.TARGET_TRIES or now - empty.get(action, -self.EMPTY_SECONDS) < self.EMPTY_SECONDS):
                    left.append(action)
                    continue
                if len(consulted) >= self.MAX_CONSULTED:
                    continue
                consulted[action] = ctx.targets(action)
                if not consulted[action]:
                    empty[action] = now
                    continue
                empty.pop(action, None)
                target = self._target(action, consulted[action], exploring, rng)
            return Decision(action, target, round(scores[action], 6), self._trace(observation, mask, ranked, ctx, action, target, epsilon, exploring, consulted, unwanted))
        return None

    @staticmethod
    def _novel_first(ranked, ctx: Context, rng) -> List[str]:
        """Ordem aleatória com peso maior para o que o Bot usou menos (Efraimidis-Spirakis)."""
        def key(action):
            used = (ctx.memory["actions"].get(action) or {}).get("n", 0)
            return rng.random() ** ((1.0 + used) ** 0.5 * (1.0 + 40 * CAUTION.get(action, 0.0)))
        return [a for _, a in sorted(((key(a), a) for _, a in ranked), reverse=True)]

    def _target(self, action, options, exploring, rng):
        if exploring:
            return rng.choice(options)
        block = self.weights.get(f"{action}>")
        scored = [(model.dot(block, model.target_features(visible.enrich(t))), i) for i, t in enumerate(options)]
        top = max(s for s, _ in scored)
        return options[rng.choice([i for s, i in scored if s == top])]

    def _trace(self, observation, mask, ranked, ctx, action, target, epsilon, exploring, consulted, unwanted) -> Dict[str, Any]:
        """Tudo o que é preciso para inspecionar e REPRODUZIR a decisão (21 §21.47-21.48)."""
        top = ranked[:5]
        confidence = 1.0 if len(ranked) == 1 else ranked[0][0] - ranked[1][0]
        return {"kind": "explore" if exploring else "exploit", "epsilon": epsilon, "considered": [[a, round(s, 4)] for s, a in top], "margin": round(confidence, 4),
                "factors": model.explain(self.weights, ctx.goal, action, model.state_features(observation), visible.enrich(target)),
                "memory": {"traits": dict(ctx.memory["traits"]), "last_action": ctx.memory.get("last_action"),
                           "actions": {a: {"n": e["n"], "mean": e["mean"]} for a, e in ctx.memory["actions"].items()}},
                "targets": consulted, "unwanted": unwanted, "targeted": sorted(a for a, m in mask.items() if m["available"] and m["target_required"])}
