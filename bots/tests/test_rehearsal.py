"""O ensaio de ponta a ponta, pequeno: roda, passa nas auditorias, aplica o choque e vira uma linha de comparação."""
import json

from bots import assessment, compare, population, rehearsal, scenario, shocks
from bots.tests.test_monitor import CONFIG
from core.models import WorldClock
from django.test import TestCase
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
        shots = report["series"]
        self.assertEqual([len(p["series"]) for p in saved][:2], [1, 2])                                           # um registro parcial por virada de dia
        self.assertEqual(saved[-1]["series"], shots[:len(saved[-1]["series"])])
        self.assertEqual(shots[-1]["at"] - shots[0]["at"], int(1.1 * 86_400))                                     # a última foto é a do fim
        self.assertAlmostEqual(sum(x["window_days"] for x in shots[1:]), 1.1, places=3)                              # os fluxos não se sobrepõem
        self.assertEqual([assessment.day_of(x, shots[0]["at"]) for x in shots][-1], 2)
        report["parameters"] = {"bots": 14, "days": 1.1, "seed": 1, "learning": True, "build": None, "experiment": {}, "balance": {}}
        report = json.loads(json.dumps(report, default=str))                       # como sai do arquivo
        report["audits"].pop("rankings")                                            # fecha depois do commit, que não acontece dentro da transação do teste
        row = compare.summary("mini", report)
        self.assertEqual((row["bots"], row["errors"], row["audit_findings"], row["bankruptcies"]), (16, 0, 0, 0))
        self.assertEqual(row["shocks"][0]["target_population"], 16)
        self.assertGreater(row["decisions"], 100)
        self.assertIsNone(row["collapse_day"])
        self.assertEqual((row["integrity"]["days_effective"], row["integrity"]["complete"], row["integrity"]["interrupted"]), (1.1, True, None))
        self.assertIsNot(row["sustainable"], True)                                                                       # 1 dia sem erro técnico não prova nada
        lines = compare.table([row]).split("\n")
        self.assertEqual((len(lines), lines[2].count("|")), (3, len(compare.COLUMNS) + 1))
        self.assertIn("| — |", lines[2])                                             # não houve colapso: ausência, não zero

    def test_a_time_limit_stops_the_whole_run_and_says_so(self):
        WorldClock.load()
        WorldClock.objects.update(world_processed_until=self.clk.now())
        run = population.start_run("curto", target_population=14, creation_interval_real_seconds=1, global_seed=1)
        scenario.apply(run, CONFIG)
        run.refresh_from_db()
        report = rehearsal.rehearse(run, days=5, step_seconds=3600, max_seconds=0)
        report["parameters"] = {"bots": 14, "days": 5}
        facts = assessment.integrity(report)
        self.assertIn("limite de 0 s", facts["interrupted"])
        self.assertEqual((facts["complete"], facts["days_requested"]), (False, 5))
        self.assertTrue(facts["audits_completed"])


class MaterialChainTests(TestCase):
    def test_the_experimental_chain_follows_the_recipes_and_is_off_by_default(self):
        from bots import economy, experiments
        from catalog import services as catalog
        from catalog.loader import sync_catalog
        sync_catalog()
        base, chain = (experiments.config(60, **c)["food_economy"]["stages"] for c in ({}, {"material_companies": 1}))
        added = {r["product"]: r for r in chain[len(base):]}
        self.assertEqual((chain[:len(base)], set(added)), (base, {"stone", "sand", "wood", "cement"}))
        self.assertEqual({i.key for i in catalog.recipe_of("cement").inputs} | {"cement"}, set(added["cement"]["stock"]))
        full = experiments.config(60, material_companies=1)
        self.assertEqual(economy.problems(full["food_economy"], full["grants"]), [])

    def test_a_builder_can_be_part_of_the_starting_economy(self):
        """A Construtora é o caminho do dinheiro público até os salários: ela nasce com gente e materiais, sem linha de produção."""
        from bots import economy, experiments
        from catalog.loader import sync_catalog
        sync_catalog()
        full = experiments.config(60, material_companies=1, builder_companies=1)
        self.assertEqual(economy.problems(full["food_economy"], full["grants"]), [])
        self.assertEqual(full["food_economy"]["stages"][-1]["type"], "construction")
        self.assertNotIn("construction_company", experiments.config(60)["grants"])
