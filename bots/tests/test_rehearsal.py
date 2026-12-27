"""O ensaio de ponta a ponta, pequeno: roda, passa nas auditorias, aplica o choque e vira uma linha de comparação."""
import json

from bots import compare, population, rehearsal, scenario, shocks
from bots.tests.test_monitor import CONFIG
from core.models import WorldClock
from players.tests.base import PlayerTestCase


class RehearsalTests(PlayerTestCase):
    def test_a_small_rehearsal_produces_a_comparable_report(self):
        WorldClock.load()
        WorldClock.objects.update(world_processed_until=self.clk.now())      # o relógio do mundo começa no do teste, como no comando de ensaio
        run = population.start_run("mini", target_population=14, creation_interval_real_seconds=1, global_seed=1)
        scenario.apply(run, CONFIG)
        run.refresh_from_db()
        saved = []
        report = rehearsal.rehearse(run, days=1.1, step_seconds=3600, checkpoint=saved.append, planned=shocks.parse([{"kind": "late_entry", "day": 0.5, "count": 2}]))
        self.assertEqual([len(p["series"]) for p in saved], list(range(2, len(report["series"]) + 1)))        # um registro parcial por virada de dia
        self.assertEqual(saved[-1]["series"], report["series"])
        report["parameters"] = {"days": 1.1, "seed": 1, "learning": True, "build": None, "experiment": {}, "balance": {}}
        report = json.loads(json.dumps(report, default=str))                       # como sai do arquivo
        report["audits"].pop("rankings")                                            # fecha depois do commit, que não acontece dentro da transação do teste
        row = compare.summary("mini", report)
        self.assertEqual((row["bots"], row["errors"], row["audit_findings"], row["bankruptcies"]), (16, 0, 0, 0))
        self.assertEqual(row["shocks"][0]["target_population"], 16)
        self.assertGreater(row["decisions"], 100)
        self.assertIsNone(row["collapse_day"])
        lines = compare.table([row]).split("\n")
        self.assertEqual((len(lines), lines[2].count("|")), (3, len(compare.COLUMNS) + 1))
        self.assertIn("| — |", lines[2])                                             # não houve colapso: ausência, não zero
