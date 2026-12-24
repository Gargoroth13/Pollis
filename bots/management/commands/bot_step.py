import time

from django.core.management.base import BaseCommand, CommandError

from bots import learning, monitor, population, runner
from bots.constants import RunStatus
from bots.models import BotRun
from bots.policy import HybridPolicy, UniformMaskedPolicy
from core import ticks


class Command(BaseCommand):
    help = "Uma passada do Bot Test (ou um laço): avança o mundo, cria Bots devidos e avalia os Bots vencidos pelo Action Registry normal."

    def add_arguments(self, parser):
        parser.add_argument("--run", type=int, required=True)
        parser.add_argument("--loop", action="store_true", help="repete até Ctrl-C")
        parser.add_argument("--sleep", type=float, default=5.0, help="segundos reais entre passadas no laço")
        parser.add_argument("--limit", type=int, default=None, help="máximo de Bots avaliados por passada")
        parser.add_argument("--worker", default="1/1", help="i/n: este processo avalia a fatia i de n. Só o 1 avança o mundo, cria Bots, mede e treina; rode um processo por núcleo (PostgreSQL)")
        parser.add_argument("--policy", choices=("rl", "uniform"), default="rl", help="rl = modelo híbrido (padrão); uniform = política de infraestrutura, sem aprendizado")

    def handle(self, *args, **o):
        run = BotRun.objects.filter(pk=o["run"]).first()
        if run is None:
            raise CommandError("execução inexistente")
        try:
            worker, workers = (int(x) for x in o["worker"].split("/"))
        except ValueError:
            worker, workers = 0, 0
        if not 1 <= worker <= workers:
            raise CommandError("--worker deve ser i/n, com 1 ≤ i ≤ n")
        leader = worker == 1
        while True:
            run.refresh_from_db()
            if run.status != RunStatus.RUNNING.value:
                self.stdout.write("execução parada")
                return
            if leader:
                ticks.advance_world()
            created = population.step(run) if leader else []
            if o["policy"] == "rl":
                version = learning.ensure_active(run)
                policy = HybridPolicy(version.weights, version.key)
            else:
                policy = UniformMaskedPolicy()
            m = runner.run_due(run, policy, limit=o["limit"], created=len(created), shard=(worker - 1, workers))
            if leader:
                population.snapshot_population(run)
                monitor.daily(run)
            if leader and o["policy"] == "rl":
                trained = learning.cycle(run)
                if trained is not None:
                    self.stdout.write(f"modelo {trained.key}: {trained.status} ({trained.training['samples']} experiências, {trained.training['seconds']} s)")
            self.stdout.write(f"criados={m.created} avaliados={m.evaluated} agiram={m.acted} erros={m.errors} fila={m.backlog_after} t={m.real_seconds:.3f}s")
            if not o["loop"]:
                return
            time.sleep(o["sleep"])
