import json

from django.core.management.base import BaseCommand

from core import provisional


class Command(BaseCommand):
    help = "Lista os valores provisórios de TODOS os sistemas (o significado de cada decisão está em DECISOES_PROVISORIAS.md)."

    def add_arguments(self, parser):
        parser.add_argument("scopes", nargs="*", help="só estes sistemas (ex.: military schools)")
        parser.add_argument("--format", choices=("text", "json"), default="text")

    def handle(self, *args, **o):
        rows = [r for r in provisional.collect() if not o["scopes"] or r.scope in o["scopes"]]
        if o["format"] == "json":
            self.stdout.write(json.dumps([r.__dict__ for r in rows], ensure_ascii=False, indent=1))
            return
        for r in rows:
            self.stdout.write(f"[{r.status}] {r.scope:14} {r.parameter:44} {r.value}  ({r.rule}; {r.source})")
