import json
from pathlib import Path

from django.core.management.base import BaseCommand

from bots import compare


class Command(BaseCommand):
    help = "Compara relatórios JSON de bot_rehearsal numa tabela; com --out grava o resumo de cada ensaio."

    def add_arguments(self, parser):
        parser.add_argument("files", nargs="+")
        parser.add_argument("--out", default=None)

    def handle(self, *args, **o):
        rows = [compare.summary(Path(f).stem, json.loads(Path(f).read_text(encoding="utf-8"))) for f in o["files"]]
        if o["out"]:
            Path(o["out"]).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        self.stdout.write(compare.table(rows))
