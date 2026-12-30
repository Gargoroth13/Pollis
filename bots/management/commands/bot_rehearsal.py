import json
import tempfile
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = ("Ensaio técnico num banco DESCARTÁVEL: cria um banco de teste, monta o cenário, roda os Bots em tempo simulado, passa todas as auditorias e destrói o banco. "
            "Não é o Bot Test e não toca em dados persistentes. Com --keep, o mundo fica numa pasta própria e `bot_resume` continua o ensaio depois de uma interrupção.")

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
        parser.add_argument("--keep", default=None, help="SQLite: pasta NOVA onde o ensaio fica salvo por inteiro, com pontos de retomada (`bot_resume`)")
        parser.add_argument("--save-every", type=float, default=600.0, help="com --keep: segundos reais entre dois pontos (sempre na virada de um dia de jogo)")
        parser.add_argument("--disk", action="store_true", help="SQLite: banco descartável em arquivo, não na memória (ensaios longos: 100 Bots por 80 dias passaram de 6 GB)")

    def handle(self, *args, **o):
        from bots import checkpoint, experiments, session, shocks, variants
        read = lambda key, empty: json.loads(o[key]) if o[key] else empty                                                                    # noqa: E731
        shocks.parse(read("shock", []))
        config = json.loads(Path(o["scenario"]).read_text(encoding="utf-8")) if o["build"] is None else None
        options = {"bots": o["bots"], "step": o["step"], "seed": o["seed"], "train_every": o["train_every"], "learning": not o["no_learning"], "build": o["build"], "experiment": read("experiment", {}),
                   "balance": read("balance", {}), "agent": read("agent", {}), "laws": read("laws", {}), "numbers": read("numbers", {}), "shocks": read("shock", []), "scenario": config}
        say = lambda text: (self.stdout.write(text), self.stdout.flush())                                                                       # noqa: E731

        def play(store=None):
            with session.environment(options, session.START):
                session.prepare_world()
                with variants.override(options["laws"], options["numbers"]):
                    if options["scenario"] is None:
                        options["scenario"] = experiments.config(o["bots"], **json.loads(o["build"]))
                    run = session.begin(options, say)
                    return session.play(run, options, say=say, days=o["days"], max_seconds=o["max_seconds"], partial=partial, persist=None if store is None else store.persist)

        out = Path(o["out"]) if o["out"] else Path(o["keep"]) / "relatorio.json" if o["keep"] else None
        partial = Path(f"{out}.parcial") if out else None
        if o["keep"]:
            folder = Path(o["keep"])
            folder.mkdir(parents=True, exist_ok=False)
            store = checkpoint.Store(folder, options, every_seconds=o["save_every"])
            with checkpoint.database(store.world, create=True):
                report = play(store)
        else:
            report = self._throwaway(play, o["disk"])
        if out:
            session.write(report, out, partial)
        self.stdout.write(session.headline(report))

    @staticmethod
    def _throwaway(play, disk):
        original = connection.settings_dict["NAME"]
        folder = tempfile.TemporaryDirectory() if disk and connection.vendor == "sqlite" else None
        if folder is not None:
            connection.settings_dict["TEST"]["NAME"] = str(Path(folder.name) / "ensaio.sqlite3")
            connection.close()                                                                      # o banco é descartável: não precisa sobreviver a uma queda da máquina
            connection.settings_dict["OPTIONS"] = {**connection.settings_dict["OPTIONS"], "init_command": "PRAGMA synchronous=OFF; PRAGMA journal_mode=MEMORY; PRAGMA cache_size=-200000;"}
        connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)          # a conexão passa a apontar para o banco descartável
        try:
            return play()
        finally:
            connection.creation.destroy_test_db(original, verbosity=0)
            if folder is not None:
                connection.settings_dict["TEST"]["NAME"] = None
                folder.cleanup()
