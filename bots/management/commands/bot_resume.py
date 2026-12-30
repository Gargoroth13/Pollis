from pathlib import Path

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Continua um ensaio salvo com `bot_rehearsal --keep PASTA`, do último ponto. Serve também para levar mais longe um ensaio que terminou (--days maior)."

    def add_arguments(self, parser):
        parser.add_argument("folder", help="a pasta do ensaio")
        parser.add_argument("--days", type=float, required=True, help="até que dia ir, contado do começo do ensaio")
        parser.add_argument("--max-seconds", type=float, default=None, help="tempo real máximo desta sessão")
        parser.add_argument("--save-every", type=float, default=600.0, help="segundos reais entre dois pontos")
        parser.add_argument("--allow-other-code", action="store_true", help="aceita continuar com um código diferente do que salvou o ponto (o relatório registra; o resultado deixa de ser comparável)")

    def handle(self, *args, **o):
        from bots import checkpoint, session, variants
        from bots.models import BotRun
        try:
            data = checkpoint.load(o["folder"])
        except checkpoint.CheckpointError as exc:
            raise CommandError(str(exc)) from exc
        store = checkpoint.Store(o["folder"], data["options"], every_seconds=o["save_every"])
        if store.code != data["code"] and not o["allow_other_code"]:
            raise CommandError(f"o ponto é do código {data['code']}, e o atual é {store.code}. Volte ao commit do ponto, ou use --allow-other-code sabendo que o resultado não será comparável")
        say = lambda text: (self.stdout.write(text), self.stdout.flush())                                                                       # noqa: E731
        options, out = data["options"], Path(o["folder"]) / "relatorio.json"
        world = checkpoint.restore(o["folder"], data)
        with checkpoint.database(world, create=False), session.environment(options, data["clock"]), variants.override(options["laws"], options["numbers"]):
            run = BotRun.objects.get()
            say(f"retomado do ponto {data['number']}, dia {(data['clock'] - run.started_game_at) / 86_400:.2f}")
            report = session.play(run, options, say=say, days=o["days"], max_seconds=o["max_seconds"], partial=Path(f"{out}.parcial"), state=data["state"], persist=store.persist)
        report["resumed_with"] = {"point_code": data["code"], "code": store.code}
        session.write(report, out, Path(f"{out}.parcial"))
        self.stdout.write(session.headline(report))
