import csv
import json
import sqlite3
import tempfile
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError


def table(path: Path, rows) -> None:
    """CSV com as colunas da primeira linha; listas e dicionários viram JSON dentro da célula."""
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    flat = lambda v: json.dumps(v, ensure_ascii=False, sort_keys=True) if isinstance(v, (dict, list)) else v                                    # noqa: E731
    with path.open("w", encoding="utf-8", newline="") as f:
        out = csv.DictWriter(f, fieldnames=list(rows[0]), extrasaction="ignore")
        out.writeheader()
        out.writerows({k: flat(v) for k, v in r.items()} for r in rows)


class Command(BaseCommand):
    help = "Diagnóstico econômico de um ensaio salvo (`bot_rehearsal --keep PASTA`): circulação do dinheiro, empresas, patrimônio, governos e cadeia do pão, em JSON e CSV. Lê uma cópia: o ensaio não muda."

    def add_arguments(self, parser):
        parser.add_argument("folder")
        parser.add_argument("--out", default=None, help="pasta de saída (padrão: PASTA/diagnostico)")

    def handle(self, *args, **o):
        from bots import checkpoint, circulation, diagnostics
        from core import clock as game_clock
        try:
            data = checkpoint.load(o["folder"])
        except checkpoint.CheckpointError as exc:
            raise CommandError(str(exc)) from exc
        out = Path(o["out"]) if o["out"] else Path(o["folder"]) / "diagnostico"
        out.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=o["folder"]) as tmp:
            copy = Path(tmp) / "mundo.sqlite3"
            source, target = sqlite3.connect(Path(o["folder"]) / data["database"]), sqlite3.connect(copy)
            source.backup(target)
            source.close()
            target.close()
            with checkpoint.database(copy, create=False), game_clock.use_clock(game_clock.ManualClock(data["clock"])):
                series = data["state"]["series"]
                result = diagnostics.full(series)
        (out / "diagnostico.json").write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        names = ("from", "to", "nature", "purpose", "cents", "entries")
        for name, days in (("diaria", 1), ("semanal", 7), ("acumulada", 10 ** 6)):
            table(out / f"circulacao_{name}.csv", [{"from_day": b["from_day"], "to_day": b["to_day"], **dict(zip(names, r))} for b in circulation.periods(series, days) for r in b["flows"]])
        for name in ("companies", "players", "governments"):
            table(out / f"{name}.csv", result[name])
        table(out / "labour.csv", [{**{k: v for k, v in w.items() if k != "sectors"}, "sector": kind, **{f"sector_{k}": v for k, v in row.items()}} for w in result["labour"] for kind, row in w["sectors"].items()])
        table(out / "bread.csv", [{"from_day": w["from_day"], "to_day": w["to_day"], **s} for w in result["bread"] for s in w["stages"]])
        self.stdout.write(json.dumps({"out": str(out), "reconciliation": result["reconciliation"], "concentration": result["concentration"], "roles": result["roles"]}, ensure_ascii=False, indent=1))
