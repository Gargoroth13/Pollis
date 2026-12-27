"""
Ensaio técnico do Bot Test: o jogo inteiro rodando com Bots, em tempo de jogo simulado, seguido de TODAS as auditorias. Serve para achar defeitos de integração e medir
desempenho. Não é o Bot Test: roda num relógio manual e, pelo comando `bot_rehearsal`, num banco descartável criado e destruído na hora (nada persistente é tocado).
"""
from __future__ import annotations

import time
from collections import Counter
from typing import Any, Callable, Dict, Optional

from catalog import services as catalog
from core import audits, clock as game_clock, experimental, ticks

from ledger.money import competence_day_of

from . import behaviour, indicators, learning, monitor, population, runner, scenario, shocks
from .constants import BotStatus
from .models import Bot, BotActionLog, BotDecisionLog, BotRun
from .policy import HybridPolicy


def audit_everything() -> Dict[str, Any]:
    return {app: r["findings"] for app, r in audits.audit_everything().items()}


def hardship(run: BotRun) -> Dict[str, Any]:
    """Quantos Bots estão com fome, hospitalizados ou sem poder trabalhar na última observação: mostra se o mundo consegue se sustentar."""
    rows = [o for o in Bot.objects.filter(run=run, status=BotStatus.ACTIVE.value).values_list("last_observation", flat=True) if o]
    return {"observed": len(rows), "no_nutrition": sum(float(o["nutrition"]) <= 0 for o in rows), "hospitalized": sum(bool(o["hospitalized"]) for o in rows),
            "work_blocked": sum(bool(o["work_blocked_by"]) for o in rows), "with_food": sum(int(o.get("food_units") or 0) > 0 for o in rows)}


def dashboard_models():
    from .dashboard import models_view
    return models_view()


def error_details(run: BotRun) -> Dict[str, int]:
    """Cada falha da execução ou da política, contada pelo texto: um ensaio com erros diz quais foram."""
    found = Counter(str((d or {}).get("error")) for d in BotDecisionLog.objects.filter(bot__run=run, result_code__in=("POLICY_EXCEPTION", "POLICY_ILLEGAL_ACTION")).values_list("exploration", flat=True))
    found.update(str((d or {}).get("error")) for d in BotActionLog.objects.filter(bot__run=run, code="EXCEPTION").values_list("detail", flat=True))
    return dict(found.most_common(20))


def percentiles(values) -> Optional[Dict[str, float]]:
    """Latência por decisão em milissegundos: média, P50, P95, P99 e a pior."""
    if not values:
        return None
    v = sorted(values)
    at = lambda q: round(v[min(len(v) - 1, int(q * len(v)))] * 1000, 1)
    return {"n": len(v), "mean": round(sum(v) / len(v) * 1000, 1), "p50": at(0.5), "p95": at(0.95), "p99": at(0.99), "max": round(v[-1] * 1000, 1)}


def rehearse(run: BotRun, *, days: float, step_seconds: int = 900, per_step: int = 5, train_every: int = learning.MIN_BATCH, learn: bool = True, planned=(),
             progress: Optional[Callable] = None, checkpoint: Optional[Callable] = None, max_seconds: Optional[float] = None) -> Dict[str, Any]:
    """`days` dias de jogo em passos de `step_seconds`. Os Bots nascem `per_step` por passo até a população-alvo (no Bot Test real a taxa é por minuto REAL)."""
    clock = game_clock.get_clock()
    end, started = clock.now() + int(days * 86_400), time.perf_counter()
    evaluated = errors = 0
    series = [indicators.snapshot()]
    latency: list = []
    applied: list = []
    first_day, interrupted = competence_day_of(clock.now()), None
    while clock.now() < end:
        if max_seconds is not None and time.perf_counter() - started > max_seconds:              # para inteiro, com as auditorias, e diz que parou
            interrupted = f"limite de {max_seconds:.0f} s reais no dia {(clock.now() - run.started_game_at) / 86_400:.2f}"
            break
        applied += shocks.due(run, planned, applied, (clock.now() - run.started_game_at) / 86_400)
        clock.advance(seconds=min(step_seconds, end - clock.now()))
        ticks.advance_world()
        for _ in range(min(per_step, run.target_population - population.active_count(run))):
            population.create_bot(run)
        version = learning.ensure_active(run)
        with catalog.static_catalog():                       # um processo só: o catálogo não muda durante o ensaio
            m = runner.run_due(run, HybridPolicy(version.weights, version.key))
        evaluated, errors = evaluated + m.evaluated, errors + m.errors
        latency += m.latencies
        if monitor.daily(run):
            population.snapshot_population(run)
            if competence_day_of(clock.now()) != first_day:                 # o primeiro disparo é do próprio dia inicial, minutos depois da foto 0: não é um dia vivido
                series.append(indicators.snapshot(series))
            if checkpoint is not None:                              # um ensaio longo que morre no meio não perde os indicadores dos dias já vividos
                checkpoint({"bots": population.active_count(run), "decisions": evaluated, "errors": errors, "seconds": round(time.perf_counter() - started, 1), "series": indicators.public(series),
                            "shocks": [s["result"] for s in applied]})
            trained = learning.cycle(run, minimum=train_every) if learn else None
            if progress is not None:
                h = hardship(run)
                progress(f"dia {(clock.now() - run.started_game_at) // 86_400}: {population.active_count(run)} bots, {evaluated} decisões, {errors} erros, {h['no_nutrition']} sem nutrição, {h['hospitalized']} hospitalizados, {time.perf_counter() - started:.0f}s"
                         + (f", {trained.key} {trained.status}" if trained else ""))
    if clock.now() - series[-1]["at"] > 3_600:                             # o fim do ensaio quase nunca cai na virada do dia: a última foto é a do último instante
        series.append(indicators.snapshot(series))
    seconds = time.perf_counter() - started
    codes = Counter(BotDecisionLog.objects.filter(bot__run=run).values_list("chosen_action", "result_code"))
    return {"bots": Bot.objects.filter(run=run, status=BotStatus.ACTIVE.value).count(), "decisions": evaluated, "errors": errors, "seconds": round(seconds, 1), "interrupted": interrupted,
            "decisions_per_second": round(evaluated / seconds, 2) if seconds else None,
            "latency_ms": percentiles(latency), "series": indicators.public(series), "shocks": [s["result"] for s in applied], "experimental": experimental.active(),
            "results": {f"{a}:{c}": n for (a, c), n in codes.most_common()}, "behaviour": behaviour.by_day(run), "archetypes": behaviour.by_archetype(run), "error_details": error_details(run), "systems": monitor.systems(run), "economy": monitor.economy_now(), "models": dashboard_models(),
            "hardship": hardship(run), "vacant_offices": scenario.inoperative(), "audits": audit_everything()}
