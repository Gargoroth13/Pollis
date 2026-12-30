"""
Ciclo de decisão do Bot (21 §21.4): observa → máscara → política → ação pelo Action Registry normal → logs → próxima avaliação.
O Bot usa o MESMO caminho do jogador (`players.registry.execute_action`); não há caminho privilegiado (CLAUDE.md §5.4). No máximo UMA ação por avaliação.
Exceções da política ou da execução NUNCA são escondidas: viram registro de decisão/ação com o código `EXCEPTION`/`POLICY_*` e texto do erro (anomalia).
"""
from __future__ import annotations

import logging
import resource
import time
from typing import Any, Dict, List, Optional, Tuple

from django.conf import settings
from django.db import connection, transaction

from catalog import services as catalog
from core import clock as game_clock
from core.prepared import first, insert_row, prepared, update_row
from core.readscope import pass_scope, read_scope, steady_scope
from players import registry

from . import memory as mem, observation, purpose, rewards, scheduler, targets
from .constants import BotStatus, WakeReason
from .models import Bot, BotActionLog, BotDecisionLog, BotRun, BotTickMetric
from .policy import Context, Decision, Policy
from .seeds import derive_seed, rng_for

log = logging.getLogger(__name__)


def game_version() -> str:
    return str(getattr(settings, "POLIS_GAME_VERSION", "dev"))


def _result_dict(result) -> Dict[str, Any]:
    return {"ok": result.ok, "code": result.code, "detail": _jsonable(result.detail)}


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (int, float, str, bool)) or value is None:
        return value
    return str(value)


@prepared
def _bot_for_update(bot_id):
    return Bot.objects.select_for_update(of=("self",)).select_related("run").filter(pk=bot_id)[:1]


@prepared
def _unfinished(bot_id, eval_no):
    return BotDecisionLog.objects.filter(bot_id=bot_id, eval_no=eval_no, next_observation__isnull=True).order_by("pk")[:1]


@prepared
def _outcome(decision_id):
    return BotActionLog.objects.filter(decision_id=decision_id).order_by("pk").values_list("action", "success")[:1]


def _claim(bot_id: int) -> Optional[Bot]:
    """
    Reserva a avaliação em uma transação curta: conta a avaliação e já agenda a próxima. Dois processos nunca avaliam o mesmo Bot vencido, e nenhuma trava fica aberta
    enquanto o Bot observa, decide e age. (Manter a do próprio jogador durante a ação quebraria a ordem global de travas: dois Bots agindo um sobre o outro poderiam se travar.)
    Se o processo cair no meio, o Bot só volta na hora agendada, com uma decisão sem resultado no log: a falha aparece, não se esconde.
    """
    with transaction.atomic():
        bot = first(_bot_for_update(bot_id))
        now = game_clock.now()
        if bot is None or bot.status != BotStatus.ACTIVE.value or bot.next_eval_at > now:
            return None
        bot.eval_count += 1
        bot.last_eval_at = now
        bot.next_eval_at = scheduler.next_eval_at(rng_for(derive_seed(bot.seed, "schedule", bot.eval_count)), now, False)
        bot.wake_reason = WakeReason.PLANNED.value
        update_row(bot, ("eval_count", "last_eval_at", "next_eval_at", "wake_reason"))
        return bot


def evaluate(bot_id: int, policy: Policy) -> Optional[Dict[str, Any]]:
    """Avalia UM Bot vencido. Devolve um resumo, ou None se o Bot não está ativo ou ainda não venceu."""
    bot = _claim(bot_id)
    if bot is None:
        return None
    now, eval_no = bot.last_eval_at, bot.eval_count
    seed = derive_seed(bot.seed, "decision", eval_no)
    rng = rng_for(seed)
    decision: Optional[Decision] = None
    code, error = "", ""
    with steady_scope(), read_scope():       # observar, montar a máscara, olhar os alvos e decidir são UMA leitura do mundo; agir vem depois, com tudo relido e revalidado
        before, mask = observation.perceive(bot.player_id)
        memory = bot.memory or mem.new_memory(bot.personality, rng_for(derive_seed(bot.seed, "traits")))
        _learn_from_previous(bot, before, memory)
        mem.seen(memory, {a: m["available"] for a, m in mask.items()}, now)
        try:
            args = (dict(before), {a: dict(m) for a, m in mask.items()}, rng)
            if getattr(policy, "uses_context", False):
                view = targets.View(bot.player_id, rng_for(derive_seed(bot.seed, "targets", eval_no)), now, bot.personality, bot.goal)
                args += (Context(bot.goal, memory, lambda action_id: targets.candidates(bot.player_id, action_id, view.rng, view), lambda action_id: purpose.wants(bot.player_id, action_id)),)
            decision = policy.decide(*args)
        except Exception as exc:                                    # noqa: BLE001 - anomalia registrada, nunca escondida
            code, error = "POLICY_EXCEPTION", f"{type(exc).__name__}: {exc}"[:300]
            log.exception("política falhou no Bot %s", bot.pk)
    if decision is not None and not (decision.action_id in mask and mask[decision.action_id]["available"]):
        code, error = "POLICY_ILLEGAL_ACTION", f"ação fora da máscara: {decision.action_id!r}"[:300]       # a máscara é lei (21 §21.21)
        decision_illegal, decision = decision, None
    else:
        decision_illegal = None
    dlog = insert_row(BotDecisionLog(
        bot=bot, at=now, eval_no=eval_no, decision_seed=seed, game_version=game_version(), model_version=policy.model_version, goal=bot.goal,
        observation=before, available_actions={a: m["available"] for a, m in mask.items()},
        chosen_action=(decision.action_id if decision else (decision_illegal.action_id if decision_illegal else None)),
        chosen_target=_jsonable(decision.target) if decision else None, score=decision.score if decision else None,
        exploration=_jsonable(decision.exploration) if decision else {}, result_code=code or ("NO_ACTION" if decision is None else "")))
    acted = False
    if decision is not None:
        acted = _act(bot, dlog, decision, before, now)
    elif error:
        dlog.exploration = {"error": error}
        dlog.save(update_fields=["exploration"])
    bot.last_observation, bot.memory = before, memory
    changed = ("last_observation", "memory")
    if acted:                                                   # quem agiu volta mais cedo do que quem não tinha o que fazer
        bot.next_eval_at = scheduler.next_eval_at(rng_for(derive_seed(bot.seed, "schedule", eval_no)), now, True)
        changed += ("next_eval_at",)
    update_row(bot, changed)
    return {"bot": bot.pk, "eval": eval_no, "action": dlog.chosen_action, "result": dlog.result_code, "acted": acted, "next_eval_at": bot.next_eval_at}


def _act(bot: Bot, dlog: BotDecisionLog, decision: Decision, before: Dict[str, Any], now: int) -> bool:
    try:
        result = registry.execute_action(bot.player_id, decision.action_id, decision.target)
        res = _result_dict(result)
    except Exception as exc:                                        # noqa: BLE001
        log.exception("execução falhou no Bot %s", bot.pk)
        res = {"ok": False, "code": "EXCEPTION", "detail": {"error": f"{type(exc).__name__}: {exc}"[:300]}}
    after = observation.balance_after(bot.player_id)
    dlog.result_code = res["code"]
    update_row(dlog, ("result_code",))
    insert_row(BotActionLog(bot=bot, decision=dlog, at=now, action=decision.action_id, target=_jsonable(decision.target), success=res["ok"], code=res["code"],
                                detail=res["detail"], energy_before=before["energy"], energy_after=after["energy"],
                                money_before=before["money_cents"], money_after=after["money_cents"]))
    return bool(res["ok"])


def _learn_from_previous(bot: Bot, current: Dict[str, Any], memory: Dict[str, Any]) -> None:
    """
    Experiência (21 §21.26): a observação de agora fecha a decisão anterior. Só aqui, DEPOIS da ação e do tempo que passou, nasce o reward (21 §21.17), que vai para o
    log (treino do modelo compartilhado) e para a memória do Bot.
    """
    prev = first(_unfinished(bot.pk, bot.eval_count - 1))
    if prev is None:
        return
    done = first(_outcome(prev.pk))
    action, ok = done if done is not None else (None, False)
    result = rewards.reward(bot.personality, bot.goal, rewards.components(prev.observation, action, ok, current, memory))
    prev.next_observation, prev.reward = current, float(result.value)
    prev.reward_parts = {s.key: float(s.amount) for s in result.steps[1:]}
    update_row(prev, ("next_observation", "reward", "reward_parts"))
    mem.record(memory, action, ok, prev.reward, prev.at)


def run_due(run: BotRun, policy: Policy, *, limit: Optional[int] = None, created: int = 0,
            shard: Tuple[int, int] = (0, 1)) -> BotTickMetric:
    """Uma passada do scheduler: avalia os Bots vencidos (do mais atrasado), mede o tempo e deixa a fila restante na métrica."""
    started, cpu_started = time.perf_counter(), time.process_time()
    now = game_clock.now()
    evaluated = acted = errors = 0
    latencies: List[float] = []
    db = {"n": 0, "seconds": 0.0}

    def timed(execute, sql, params, many, context):
        t0 = time.perf_counter()
        try:
            return execute(sql, params, many, context)
        finally:
            db["n"] += 1
            db["seconds"] += time.perf_counter() - t0

    with connection.execute_wrapper(timed), catalog.static_catalog(), pass_scope():
        for bot_id in scheduler.due(now, limit=limit, run_id=run.pk, shard=shard):
            began = time.perf_counter()
            try:
                res = evaluate(bot_id, policy)
            except Exception:                                       # noqa: BLE001 - falha de infraestrutura: contada e registrada, a passada continua
                log.exception("avaliação falhou no Bot %s", bot_id)
                errors += 1
                continue
            if res is None:
                continue
            evaluated += 1
            latencies.append(time.perf_counter() - began)
            acted += int(res["acted"])
            errors += int(res["result"] in ("EXCEPTION", "POLICY_EXCEPTION", "POLICY_ILLEGAL_ACTION"))
        backlog = scheduler.backlog(now, run.pk)
    metric = BotTickMetric.objects.create(run=run, game_at=now, real_seconds=time.perf_counter() - started, created=created, evaluated=evaluated, acted=acted,
                                        errors=errors, backlog_after=backlog, db_queries=db["n"], db_seconds=db["seconds"],
                                        cpu_seconds=time.process_time() - cpu_started,
                                        rss_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
    metric.latencies = latencies                       # só em memória: quem mede um ensaio agrega os percentis
    return metric
