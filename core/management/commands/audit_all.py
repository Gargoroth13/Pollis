from django.core.management.base import BaseCommand, CommandError

from core.audits import AUDITS, audit_app


class Command(BaseCommand):
    help = "Roda todas as auditorias do jogo (só leitura) e termina com erro se alguma encontrar um problema."

    def add_arguments(self, parser):
        parser.add_argument("apps", nargs="*", help=f"só estas (padrão: todas): {', '.join(AUDITS)}")

    def handle(self, *args, **o):
        unknown = sorted(set(o["apps"]) - set(AUDITS))
        if unknown:
            raise CommandError(f"auditoria desconhecida: {', '.join(unknown)}")
        bad = []
        for app in o["apps"] or AUDITS:
            r = audit_app(app)
            self.stdout.write(f"{app}: {'íntegro' if r['ok'] else str(r['total']) + ' problema(s)'} ({r['seconds']}s)")
            for f in r["findings"]:
                self.stdout.write(f"  {f}")
            bad += [] if r["ok"] else [app]
        if bad:
            raise CommandError(f"problemas em: {', '.join(bad)}")
