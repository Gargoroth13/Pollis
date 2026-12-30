"""Interromper e retomar um ensaio dá o MESMO mundo que não interromper (GD 2026-12-30, seção 13). Processos de verdade: nada sobra na memória entre um e outro."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from bots import checkpoint
from bots.tests.test_monitor import CONFIG
from django.conf import settings
from django.test import SimpleTestCase

REAL_TIME = ("real", "anchor", "password", "date_joined", "training", "performance")            # o que mede o relógio de verdade muda de uma execução para outra


def world(folder) -> dict:
    base, out = sqlite3.connect(Path(folder) / "mundo.sqlite3"), {}
    names = [n for (n,) in base.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'") if n not in ("django_migrations", "bots_bottickmetric")]
    for name in names:
        columns = [r[1] for r in base.execute(f'pragma table_info("{name}")') if not any(x in r[1] for x in REAL_TIME)]
        if name == "rankings_qolsnapshot":
            columns.remove("metrics")
        out[name] = sorted(map(repr, base.execute("select {} from \"{}\"".format(", ".join(f'"{c}"' for c in columns), name))))
    base.close()
    return out


class ResumeTests(SimpleTestCase):
    def run_command(self, *args):
        env = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "POLIS_EXPECT_DB")}
        done = subprocess.run([sys.executable, "-B", "manage.py", *map(str, args)], cwd=settings.BASE_DIR, env=env, capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    def test_interrupted_and_resumed_equals_continuous(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "cenario.json").write_text(json.dumps(CONFIG), encoding="utf-8")
            common = ("bot_rehearsal", "--scenario", tmp / "cenario.json", "--bots", 22, "--step", 3600, "--seed", 5, "--train-every", 60, "--shock", '[{"day": 0.2, "kind": "late_entry", "count": 2}]')
            code, text = self.run_command(*common, "--days", 0.7, "--keep", tmp / "inteiro")
            self.assertEqual(code, 0, text[-1500:])
            code, text = self.run_command(*common, "--days", 0.45, "--keep", tmp / "partes")
            self.assertEqual(code, 0, text[-1500:])
            with open(tmp / "partes" / "mundo.sqlite3", "r+b") as broken:                 # como depois de uma queda no meio de um passo: a retomada não usa o banco em uso
                broken.write(b"x" * 4096)
            code, text = self.run_command("bot_resume", tmp / "partes", "--days", 0.7, "--allow-other-code")
            self.assertEqual(code, 0, text[-1500:])
            one, two = world(tmp / "inteiro"), world(tmp / "partes")
            self.assertEqual([t for t in one if one[t] != two[t]], [])
            self.assertGreater(len(one["bots_botdecisionlog"]), 100)
            reports = [json.loads((tmp / f / "relatorio.json").read_text(encoding="utf-8")) for f in ("inteiro", "partes")]
            for key in ("series", "decisions", "errors", "shocks", "audits", "integrity", "outcome", "public_costs"):
                self.assertEqual(reports[0][key], reports[1][key], key)
            self.assertEqual(len(reports[1]["shocks"]), 1)                                # o choque já aplicado não se repete na retomada
            code, text = self.run_command(*common, "--days", 1, "--keep", tmp / "partes")
            self.assertNotEqual(code, 0)                                                    # uma pasta já usada nunca é sobrescrita

    def test_there_is_nothing_to_resume_without_a_point(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(checkpoint.CheckpointError):
            checkpoint.load(tmp)
