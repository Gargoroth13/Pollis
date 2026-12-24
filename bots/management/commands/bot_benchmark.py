"""
Capacidade do Bot Test, medida (21 §21.52): quantas decisões por segundo N processos fazem com P Bots no mesmo mundo, e se isso acompanha o relógio acelerado.

Banco DESCARTÁVEL e semente fixa. Cada rodada anda o relógio `--step` segundos de jogo, avança o mundo uma vez (só um processo faz isso) e avalia todos os Bots vencidos, fatiados entre os processos.
"""
import json
import multiprocessing
import os
import time
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, connections

REAL_SECONDS_PER_GAME_DAY = 600                 # 21: 1 dia de jogo = 10 minutos reais


def _machine_cpu():
    """(ocupado, total) da máquina inteira, banco incluído. None onde não existe /proc."""
    try:
        values = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:]]
    except OSError:
        return None
    return sum(values) - values[3] - values[4], sum(values)


def _worker(index, total, run_id, now, database, results):
    try:
        results.put(_evaluate(index, total, run_id, now, database))
    except Exception as exc:                                       # noqa: BLE001 - o processo-pai precisa saber, senão esperaria para sempre
        results.put({"failure": f"{type(exc).__name__}: {exc}"})
    finally:
        connections.close_all()


def _evaluate(index, total, run_id, now, database):
    from bots import learning, runner
    from bots.models import BotRun
    from bots.policy import HybridPolicy
    from core import clock
    connection.settings_dict["NAME"] = database
    with clock.use_clock(clock.ManualClock(now)):
        run = BotRun.objects.get(pk=run_id)
        version = learning.ensure_active(run)
        m = runner.run_due(run, HybridPolicy(version.weights, version.key), shard=(index, total))
    return {"latencies": m.latencies, "evaluated": m.evaluated, "errors": m.errors, "queries": m.db_queries, "db_seconds": m.db_seconds, "cpu_seconds": m.cpu_seconds, "rss_mb": m.rss_mb,
            "seconds": m.real_seconds}


class Command(BaseCommand):
    help = "Mede decisões por segundo, latência (média, P95, P99), consultas, CPU e memória com N processos, num banco descartável."

    def add_arguments(self, parser):
        parser.add_argument("--bots", type=int, default=1000)
        parser.add_argument("--workers", type=int, nargs="+", default=[1, 2])
        parser.add_argument("--rounds", type=int, default=3)
        parser.add_argument("--warmup", type=int, default=4, help="rodadas antes de medir, com o maior número de processos")
        parser.add_argument("--step", type=int, default=1200, help="segundos de jogo por rodada")
        parser.add_argument("--seed", type=int, default=1)
        parser.add_argument("--out", default=None)

    def handle(self, *args, **o):
        from bots import experiments, population, rehearsal, scenario
        from catalog.loader import sync_catalog
        from core import clock as game_clock, ticks
        from core.models import WorldClock
        if connection.vendor != "postgresql" and max(o["workers"]) > 1:
            raise CommandError("vários processos no mesmo banco só no PostgreSQL")
        original = connection.settings_dict["NAME"]
        connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)
        database = connection.settings_dict["NAME"]
        rows = []
        try:
            clock = game_clock.ManualClock(1_750_000_000)
            with game_clock.use_clock(clock):
                WorldClock.load()
                WorldClock.objects.update(world_processed_until=clock.now())
                sync_catalog()
                run = population.start_run("capacidade", target_population=o["bots"], creation_interval_real_seconds=1, global_seed=o["seed"])
                began = time.perf_counter()
                scenario.apply(run, experiments.config(o["bots"]))
                run.refresh_from_db()
                while population.active_count(run) < o["bots"]:
                    population.create_bot(run)
                self.stdout.write(f"{o['bots']} Bots criados em {time.perf_counter() - began:.0f}s")
                self.stdout.flush()
                for _ in range(o["warmup"]):
                    self._round(run, clock, ticks, max(o["workers"]), o["step"], database)
                for workers in o["workers"]:
                    rows.append(self._measure(run, clock, ticks, workers, o, database, rehearsal))
                    self.stdout.write(json.dumps(rows[-1], ensure_ascii=False))
                    self.stdout.flush()
        finally:
            connection.creation.destroy_test_db(original, verbosity=0)
        report = {"bots": o["bots"], "rounds": o["rounds"], "step": o["step"], "seed": o["seed"], "database": connection.vendor, "cpus": os.cpu_count(), "results": rows}
        if o["out"]:
            Path(o["out"]).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    @staticmethod
    def _round(run, clock, ticks, workers, step, database):
        clock.advance(seconds=step)
        began = time.perf_counter()
        ticks.advance_world()
        world = time.perf_counter() - began
        connections.close_all()                                    # cada processo abre a sua conexão
        context = multiprocessing.get_context("fork")
        results = context.Queue()
        began = time.perf_counter()
        children = [context.Process(target=_worker, args=(i, workers, run.pk, clock.now(), database, results)) for i in range(workers)]
        for c in children:
            c.start()
        parts = [results.get() for _ in children]
        for c in children:
            c.join()
        failed = [p["failure"] for p in parts if "failure" in p]
        if failed:
            raise CommandError(f"processo falhou: {failed[0]}")
        return parts, time.perf_counter() - began, world

    def _measure(self, run, clock, ticks, workers, o, database, rehearsal):
        parts, wall, world, before = [], 0.0, 0.0, _machine_cpu()
        for _ in range(o["rounds"]):
            p, seconds, tick = self._round(run, clock, ticks, workers, o["step"], database)
            parts, wall, world = parts + p, wall + seconds, world + tick
        after = _machine_cpu()
        done = sum(p["evaluated"] for p in parts)
        game_seconds = o["rounds"] * o["step"]
        real_available = game_seconds * REAL_SECONDS_PER_GAME_DAY / 86_400
        return {"workers": workers, "decisions": done, "errors": sum(p["errors"] for p in parts), "decisions_per_second": round(done / wall, 1), "latency_ms": rehearsal.percentiles([x for p in parts for x in p["latencies"]]),
                "queries_per_decision": round(sum(p["queries"] for p in parts) / max(1, done), 1), "db_share": round(sum(p["db_seconds"] for p in parts) / max(1e-9, sum(p["seconds"] for p in parts)), 2),
                "cpu_seconds_per_decision_ms": round(1000 * sum(p["cpu_seconds"] for p in parts) / max(1, done), 1), "machine_cpu": None if before is None else round((after[0] - before[0]) / max(1, after[1] - before[1]), 2),
                "rss_mb": round(max(p["rss_mb"] for p in parts)), "world_tick_seconds": round(world / o["rounds"], 2), "wall_seconds": round(wall + world, 1),
                "real_seconds_available": round(real_available, 1), "clock_ratio": round((wall + world) / real_available, 2)}
