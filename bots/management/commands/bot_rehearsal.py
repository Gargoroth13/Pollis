import contextlib
import json
import tempfile
from pathlib import Path

from django.core.management.base import BaseCommand
from django.conf import settings
from django.db import connection


@contextlib.contextmanager
def _balance(changes):
    """Números de `players.balance` trocados só enquanto o ensaio roda."""
    before = getattr(settings, "POLIS_BALANCE", None)
    settings.POLIS_BALANCE = {**(before or {}), **changes}
    try:
        yield
    finally:
        settings.POLIS_BALANCE = before


class Command(BaseCommand):
    help = ("Ensaio técnico num banco DESCARTÁVEL: cria um banco de teste, monta o cenário, roda os Bots em tempo simulado, passa todas as auditorias e destrói o banco. "
            "Não é o Bot Test e não toca em dados persistentes.")

    def add_arguments(self, parser):
        parser.add_argument("--scenario", default=str(Path(__file__).resolve().parents[2] / "scenarios" / "ensaio.json"))
        parser.add_argument("--build", default=None, help='monta o cenário por `bots.experiments`: objeto JSON com os parâmetros, ex. \'{"player_reais": 25000}\'')
        parser.add_argument("--experiment", default=None, help="objeto JSON de parâmetros experimentais (`core.experimental`)")
        parser.add_argument("--balance", default=None, help="objeto JSON que troca números de `players.balance` SÓ neste ensaio, ex. '{\"health_nutrition_penalty_max\": 6}'")
        parser.add_argument("--agent", default=None, help="objeto JSON com botões técnicos do agente (`bots.tuning`), ex. '{\"discount\": 0.9}'")
        parser.add_argument("--laws", default=None, help='leis diferentes no dia zero (`bots.variants`), ex. \'{"sales_tax": {"percent": 5}}\'')
        parser.add_argument("--numbers", default=None, help='tabelas provisórias trocadas SÓ neste ensaio (`bots.variants`), ex. \'{"automatic_sales_per_star": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0}}\'')
        parser.add_argument("--no-learning", action="store_true", help="mantém o modelo neutro do começo ao fim (grupo de controle)")
        parser.add_argument("--shock", default=None, help='objeto JSON com choques: [{"day": n, "kind": "..."}] (`bots.shocks`)')
        parser.add_argument("--bots", type=int, default=40)
        parser.add_argument("--days", type=float, default=5)
        parser.add_argument("--step", type=int, default=900, help="segundos de jogo por passo")
        parser.add_argument("--seed", type=int, default=1)
        parser.add_argument("--train-every", type=int, default=2000, help="experiências por treino")
        parser.add_argument("--out", default=None, help="grava o relatório JSON completo aqui; a cada dia de jogo, os indicadores até ali vão para o mesmo nome com .parcial")
        parser.add_argument("--max-seconds", type=float, default=None, help="tempo real máximo: para inteiro, roda as auditorias e registra a interrupção")
        parser.add_argument("--disk", action="store_true", help="SQLite: banco descartável em arquivo, não na memória (ensaios longos: 100 Bots por 80 dias passaram de 6 GB)")

    def handle(self, *args, **o):
        from bots import population, rehearsal, scenario, tuning, variants
        from core import clock as game_clock
        from bots import experiments, shocks
        from catalog.loader import sync_catalog
        from core import experimental
        experiment = json.loads(o["experiment"]) if o["experiment"] else {}
        balance = json.loads(o["balance"]) if o["balance"] else {}
        agent = json.loads(o["agent"]) if o["agent"] else {}
        laws, numbers = (json.loads(o[k]) if o[k] else {} for k in ("laws", "numbers"))
        planned = shocks.parse(json.loads(o["shock"]) if o["shock"] else [])
        original = connection.settings_dict["NAME"]
        partial = Path(o["out"] + ".parcial") if o["out"] else None
        save = None if partial is None else lambda data: partial.write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")
        folder = tempfile.TemporaryDirectory() if o["disk"] and connection.vendor == "sqlite" else None
        if folder is not None:
            connection.settings_dict["TEST"]["NAME"] = str(Path(folder.name) / "ensaio.sqlite3")
            connection.close()                                                                      # o banco é descartável: não precisa sobreviver a uma queda da máquina
            connection.settings_dict["OPTIONS"] = {**connection.settings_dict["OPTIONS"], "init_command": "PRAGMA synchronous=OFF; PRAGMA journal_mode=MEMORY; PRAGMA cache_size=-200000;"}
        connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)          # a conexão passa a apontar para o banco descartável
        try:
            with game_clock.use_clock(game_clock.ManualClock(1_750_000_000)), experimental.experiment(experiment), tuning.override(agent), _balance(balance), contextlib.ExitStack() as stack:
                from core.models import WorldClock
                WorldClock.load()
                WorldClock.objects.update(world_processed_until=game_clock.now())
                sync_catalog()
                stack.enter_context(variants.override(laws, numbers))             # depois do catálogo: há leis por produto
                config = json.loads(Path(o["scenario"]).read_text(encoding="utf-8")) if o["build"] is None else experiments.config(o["bots"], **json.loads(o["build"]))
                run = population.start_run("ensaio", target_population=o["bots"], creation_interval_real_seconds=1, global_seed=o["seed"])
                self.stdout.write(json.dumps(scenario.apply(run, config), ensure_ascii=False))
                run.refresh_from_db()
                report = rehearsal.rehearse(run, days=o["days"], step_seconds=o["step"], train_every=o["train_every"], learn=not o["no_learning"], planned=planned, max_seconds=o["max_seconds"], checkpoint=save, progress=lambda t: (self.stdout.write(t), self.stdout.flush()))
        finally:
            connection.creation.destroy_test_db(original, verbosity=0)
            if folder is not None:
                connection.settings_dict["TEST"]["NAME"] = None
                folder.cleanup()
        report["parameters"] = {"bots": o["bots"], "days": o["days"], "step": o["step"], "seed": o["seed"], "train_every": o["train_every"], "learning": not o["no_learning"], "build": o["build"],
                                "experiment": experiment, "balance": balance, "laws": laws, "numbers": numbers, "agent": {**tuning.DEFAULTS, **agent}, "shocks": o["shock"], "scenario": config}
        from bots import assessment
        report["integrity"], report["outcome"], report["public_costs"] = assessment.integrity(report), assessment.classify(report["series"]), assessment.public_costs(report["series"])
        if o["out"]:
            Path(o["out"]).write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            partial.unlink(missing_ok=True)
        self.stdout.write(json.dumps({k: report[k] for k in ("bots", "decisions", "errors", "seconds", "decisions_per_second", "hardship", "vacant_offices", "integrity", "outcome", "public_costs", "audits")}, ensure_ascii=False, indent=1))
