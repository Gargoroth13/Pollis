import json
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = ("Ensaio técnico num banco DESCARTÁVEL: cria um banco de teste, monta o cenário, roda os Bots em tempo simulado, passa todas as auditorias e destrói o banco. "
            "Não é o Bot Test e não toca em dados persistentes.")

    def add_arguments(self, parser):
        parser.add_argument("--scenario", default=str(Path(__file__).resolve().parents[2] / "scenarios" / "ensaio.json"))
        parser.add_argument("--bots", type=int, default=40)
        parser.add_argument("--days", type=float, default=5)
        parser.add_argument("--step", type=int, default=900, help="segundos de jogo por passo")
        parser.add_argument("--seed", type=int, default=1)
        parser.add_argument("--train-every", type=int, default=2000, help="experiências por treino")
        parser.add_argument("--out", default=None, help="grava o relatório JSON completo aqui")

    def handle(self, *args, **o):
        from bots import population, rehearsal, scenario
        from core import clock as game_clock
        config = json.loads(Path(o["scenario"]).read_text(encoding="utf-8"))
        original = connection.settings_dict["NAME"]
        connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)          # a conexão passa a apontar para o banco descartável
        try:
            with game_clock.use_clock(game_clock.ManualClock(1_750_000_000)):
                from core.models import WorldClock
                WorldClock.load()
                WorldClock.objects.update(world_processed_until=game_clock.now())
                run = population.start_run("ensaio", target_population=o["bots"], creation_interval_real_seconds=1, global_seed=o["seed"])
                self.stdout.write(json.dumps(scenario.apply(run, config), ensure_ascii=False))
                run.refresh_from_db()
                report = rehearsal.rehearse(run, days=o["days"], step_seconds=o["step"], train_every=o["train_every"], progress=lambda t: (self.stdout.write(t), self.stdout.flush()))
        finally:
            connection.creation.destroy_test_db(original, verbosity=0)
        if o["out"]:
            Path(o["out"]).write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        self.stdout.write(json.dumps({k: report[k] for k in ("bots", "decisions", "errors", "seconds", "decisions_per_second", "hardship", "vacant_offices", "audits")}, ensure_ascii=False, indent=1))
