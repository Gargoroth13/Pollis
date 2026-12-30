"""
Treinamento, avaliação e promoção do modelo compartilhado (21 §21.29-21.33).

  train     experiências acumuladas (em lote) → checkpoint NOVO, experimental; o anterior nunca é sobrescrito
  evaluate  compara com o modelo de origem em experiências que o treino não viu, por arquétipo e por sistema; aponta melhoras e regressões
  promote   só ativa quem passou na avaliação; `rollback` volta a um modelo que já foi ativo

Nada aqui muda regra do jogo nem dá informação nova ao Bot. Os números são parâmetros técnicos (21 §21.31), a calibrar com as medições.
"""
from __future__ import annotations

import copy
import random
import time
from collections import defaultdict
from typing import Any, Dict, List, Optional

from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from core import clock as game_clock

from . import model, tuning, visible
from .actions import system_of
from .constants import ModelStatus
from .models import BotDecisionLog, BotRun, ModelVersion
from .seeds import derive_seed

MIN_BATCH, MAX_BATCH = 2_000, 20_000            # experiências por treino
EPOCHS = 3
HOLDOUT = 10                                    # 1 em cada 10 experiências fica fora do treino e serve à avaliação
MAX_ERROR_GROWTH = 1.05                         # o erro de previsão pode piorar no máximo 5%
MAX_REWARD_DROP = 0.02                          # queda tolerada no reward médio das escolhas que o modelo novo repetiria
MIN_MATCHES = 30                                # menos coincidências que isto não provam nada sobre o reward


def active() -> Optional[ModelVersion]:
    return ModelVersion.objects.filter(status=ModelStatus.ACTIVE.value).first()


def ensure_active(run: Optional[BotRun] = None) -> ModelVersion:
    """O primeiro modelo (NN-001) é neutro: pesos zero, só exploração e memória individual decidem."""
    current = active()
    if current is not None:
        return current
    try:
        with transaction.atomic():
            return _new_version(run, None, {}, {"samples": 0, "note": "modelo inicial neutro"}, ModelStatus.ACTIVE)
    except IntegrityError:                          # outro processo do Bot Test criou o mesmo NN-001 neste instante
        return active()


def _new_version(run, parent, weights, training, status, **extra) -> ModelVersion:
    number = ModelVersion.objects.aggregate(m=Max("number"))["m"] or 0        # `number` é único: dois treinos simultâneos não gravam o mesmo
    return ModelVersion.objects.create(number=number + 1, parent=parent, run=run, status=status.value, weights=weights, training=training,
                                       hyperparameters={"discount": tuning.get("discount"), "learning_rate": tuning.get("learning_rate"), "realised": tuning.get("realised"), "epochs": EPOCHS, "holdout": HOLDOUT},
                                       created_real_at=timezone.now(), created_game_at=game_clock.now(), **extra)


# --- experiências ----------------------------------------------------------------------------------------------------------------------

def pending(run: BotRun) -> int:
    return _new_decisions(run).count()


def _last_trained() -> int:
    return ModelVersion.objects.aggregate(m=Max("last_decision_id"))["m"] or 0


def _new_decisions(run: BotRun):
    return BotDecisionLog.objects.filter(bot__run=run, pk__gt=_last_trained(), reward__isnull=False)


def _samples(first: int, last: int, run: BotRun) -> List[Dict[str, Any]]:
    rows = (BotDecisionLog.objects.filter(bot__run=run, pk__gte=first, pk__lte=last, reward__isnull=False).order_by("pk")
            .values("pk", "goal", "observation", "available_actions", "chosen_action", "chosen_target", "reward", "next_observation", "result_code", "bot__archetype", "bot_id"))
    out = []
    for r in rows.iterator():
        out.append({"id": r["pk"], "goal": r["goal"], "archetype": r["bot__archetype"], "bot": r["bot_id"], "action": r["chosen_action"], "target": r["chosen_target"], "reward": r["reward"],
                    "ok": r["result_code"] == "OK", "phi": model.state_features(r["observation"]), "next": model.state_features(r["next_observation"]),
                    "actions": [a for a, ok in r["available_actions"].items() if ok]})
    visible.prefetch(s["target"] for s in out)
    ahead: Dict[int, float] = {}
    tail: Dict[int, float] = {}
    last: Dict[int, Dict[str, Any]] = {}
    for s in out:
        s["target"] = visible.enrich(s["target"])
    for s in reversed(out):                                  # retorno descontado que o Bot de fato teve dali em diante, dentro do lote; o que vem depois do lote é `tail` × valor da última situação
        gamma = tuning.get("discount")
        s["return"] = ahead[s["bot"]] = s["reward"] + gamma * ahead.get(s["bot"], 0.0)
        s["last"] = last.setdefault(s["bot"], s)
        s["tail"] = tail[s["bot"]] = gamma * tail.get(s["bot"], 1.0)
    return out


def _target_value(weights, s, tails: Dict[int, float]) -> float:
    """
    O que a nota deveria ter sido: `realised` do retorno que de fato veio até o fim do lote (completado com o valor da última situação) e o resto do alvo de um passo só, o reward mais o valor da melhor
    ação seguinte. O alvo de um passo usa o MÁXIMO de notas incertas e por isso só sobe: no ensaio de 90 dias o modelo previa 3,3 onde vinha 0,4, e nenhum modelo novo foi aprovado do 13º dia em diante.
    O conjunto de ações da avaliação seguinte é aproximado pelo desta (muda pouco de uma avaliação para outra).
    """
    share, end = tuning.get("realised"), s["last"]
    if share and end["id"] not in tails:
        tails[end["id"]] = model.best_value(weights, end["goal"], end["next"], end["actions"])
    lived = share * (s["return"] + s["tail"] * tails[end["id"]]) if share else 0.0
    return lived + ((1 - share) * (s["reward"] + tuning.get("discount") * model.best_value(weights, s["goal"], s["next"], s["actions"])) if share < 1 else 0.0)


# --- treino ----------------------------------------------------------------------------------------------------------------------------------

def _fit(weights, learn: List[Dict[str, Any]], rng: random.Random) -> List[float]:
    """Ajusta `weights` às experiências; devolve o erro médio de cada passada."""
    losses, rate = [], tuning.get("learning_rate")
    for _ in range(EPOCHS):
        frozen, tails = copy.deepcopy(weights), {}           # alvo fixo dentro da época (estabilidade)
        rng.shuffle(learn)
        total = 0.0
        for s in learn:
            error = _target_value(frozen, s, tails) - model.score(weights, s["goal"], s["action"], s["phi"], s["target"])
            model.update(weights, s["goal"], s["action"], s["phi"], s["target"], error, rate)
            total += error * error
        losses.append(round(total / max(1, len(learn)), 6))
    seen = weights.setdefault(model.SEEN, {})
    for s in learn:
        seen[s["action"]] = seen.get(s["action"], 0) + 1
    return losses


def train(run: BotRun, *, minimum: int = MIN_BATCH, maximum: int = MAX_BATCH) -> Optional[ModelVersion]:
    """Um lote de experiências novas → um checkpoint experimental. None se ainda não há experiências suficientes. Reproduzível: mesma origem + mesmos dados = mesmos pesos."""
    started = time.perf_counter()
    ids = list(_new_decisions(run).order_by("pk").values_list("pk", flat=True)[:maximum])
    if len(ids) < max(1, minimum):
        return None
    parent = ensure_active(run)
    samples = _samples(ids[0], ids[-1], run)
    learn = [s for s in samples if s["action"] and s["id"] % HOLDOUT]
    weights = copy.deepcopy(parent.weights)
    rng = random.Random(derive_seed(run.global_seed, "training", ids[-1]))
    losses = _fit(weights, learn, rng)
    weights = {b: {k: round(v, 6) for k, v in sorted(w.items())} for b, w in sorted(weights.items())}
    with transaction.atomic():
        return _new_version(run, parent, weights, {"samples": len(samples), "trained_on": len(learn), "loss_by_epoch": losses,
                                                   "mean_reward": round(sum(s["reward"] for s in samples) / len(samples), 6),
                                                   "seconds": round(time.perf_counter() - started, 3)},
                            ModelStatus.EXPERIMENTAL, first_decision_id=ids[0], last_decision_id=ids[-1])


# --- avaliação -------------------------------------------------------------------------------------------------------------------------------------

def _measure(weights, samples) -> Dict[str, Any]:
    """
    Erro ao prever o retorno que de fato veio até o fim do lote, completado com o valor que o PRÓPRIO modelo dá à última situação; e, nas decisões em que este modelo escolheria a MESMA ação registrada, o reward médio que ela rendeu (avaliação por replay).

    Sem completar o retorno, a régua punia todo modelo que aprendesse a olhar além do lote: em 10 dias de ensaio nenhum modelo era aprovado depois do quarto dia.
    """
    groups: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: defaultdict(list))
    invalid, tails = 0, {}
    for s in samples:
        end = s["last"]
        if end["id"] not in tails:
            tails[end["id"]] = model.best_value(weights, end["goal"], end["next"], end["actions"])
        error = (s["return"] + s["tail"] * tails[end["id"]] - model.score(weights, s["goal"], s["action"], s["phi"], s["target"])) ** 2
        choice = max(s["actions"], key=lambda a: (model.preference(weights, s["goal"], a, s["phi"], tuning.get("doubt")), a))
        invalid += choice not in s["actions"]
        for key in ("all", f"archetype:{s['archetype']}", f"system:{system_of(s['action'])}"):
            groups[key]["error"].append(error)
            if choice == s["action"]:
                groups[key]["reward"].append(s["reward"])
    out = {k: {"n": len(g["error"]), "error": round(sum(g["error"]) / len(g["error"]), 6), "matches": len(g["reward"]),
               "reward": round(sum(g["reward"]) / len(g["reward"]), 6) if g["reward"] else None} for k, g in sorted(groups.items())}
    return {"groups": out, "invalid_actions": invalid}


def evaluate(version: ModelVersion) -> ModelVersion:
    """Compara com o modelo de origem no conjunto reservado. Melhoras e regressões aparecem separadas (21 §21.32); a aprovação é objetiva."""
    samples = [s for s in _samples(version.first_decision_id, version.last_decision_id, version.run) if s["action"] and s["id"] % HOLDOUT == 0]
    new, old = _measure(version.weights, samples), _measure(version.parent.weights if version.parent else {}, samples)
    changes = {}
    for key, g in new["groups"].items():
        o = old["groups"].get(key)
        if o and g["reward"] is not None and o["reward"] is not None and min(g["matches"], o["matches"]) >= MIN_MATCHES:
            changes[key] = round(g["reward"] - o["reward"], 6)
    a, b = new["groups"].get("all"), old["groups"].get("all")
    checks = {"has_holdout": bool(samples), "no_invalid_actions": new["invalid_actions"] == 0,
              "error_not_worse": bool(a and b and a["error"] <= b["error"] * MAX_ERROR_GROWTH + 1e-9), "reward_not_worse": changes.get("all", 0.0) >= -MAX_REWARD_DROP}
    version.evaluation = {"holdout": len(samples), "new": new, "previous": old, "reward_change": changes,
                          "improved": sorted(k for k, v in changes.items() if v > MAX_REWARD_DROP), "regressed": sorted(k for k, v in changes.items() if v < -MAX_REWARD_DROP),
                          "checks": checks}
    version.status = (ModelStatus.APPROVED if all(checks.values()) else ModelStatus.EVALUATED).value
    version.save(update_fields=["evaluation", "status"])
    return version


# --- promoção e volta ---------------------------------------------------------------------------------------------------------------------------------

def _activate(version: ModelVersion) -> ModelVersion:
    ModelVersion.objects.filter(status=ModelStatus.ACTIVE.value).exclude(pk=version.pk).update(status=ModelStatus.RETIRED.value)
    version.status = ModelStatus.ACTIVE.value
    version.save(update_fields=["status"])
    return version


def promote(version_id: int) -> bool:
    with transaction.atomic():
        version = ModelVersion.objects.select_for_update().filter(pk=version_id, status=ModelStatus.APPROVED.value).first()
        return version is not None and bool(_activate(version))


def rollback(number: int) -> bool:
    """Volta a um modelo que já esteve ativo."""
    with transaction.atomic():
        version = ModelVersion.objects.select_for_update().filter(number=number, status=ModelStatus.RETIRED.value).first()
        return version is not None and bool(_activate(version))


def cycle(run: BotRun, *, minimum: int = MIN_BATCH) -> Optional[ModelVersion]:
    """Treina, avalia e, se aprovado, ativa. É o que o laço do Bot Test chama a cada passada (não faz nada até haver um lote)."""
    version = train(run, minimum=minimum)
    if version is not None:
        evaluate(version)
        promote(version.pk)
        version.refresh_from_db()
    return version


# --- replay (21 §21.48) ----------------------------------------------------------------------------------------------------------------------------------

def replay(decision_id: int) -> Dict[str, Any]:
    """Refaz a decisão a partir do que foi registrado (observação, máscara, alvos vistos, memória, seed e versão do modelo) e diz se saiu igual."""
    from .policy import Context, HybridPolicy
    from .seeds import rng_for
    d = BotDecisionLog.objects.get(pk=decision_id)
    if not d.model_version.startswith("NN-") or "memory" not in d.exploration:
        return {"reproducible": False, "reason": "NOT_A_MODEL_DECISION", "decision": decision_id}
    version = ModelVersion.objects.get(number=int(d.model_version[3:]))
    targets = d.exploration["targets"]
    mask = {a: {"available": ok, "target_required": a in targets or a in d.exploration["targeted"], "code": ""} for a, ok in d.available_actions.items()}
    again = HybridPolicy(version.weights, version.key).decide(d.observation, mask, rng_for(d.decision_seed), Context(d.goal, d.exploration["memory"], lambda a: targets.get(a, []), lambda a: a not in d.exploration.get("unwanted", ())))
    same = again is not None and (again.action_id, again.target) == (d.chosen_action, d.chosen_target)
    return {"reproducible": True, "decision": decision_id, "same": same, "recorded": [d.chosen_action, d.chosen_target],
            "replayed": None if again is None else [again.action_id, again.target]}
