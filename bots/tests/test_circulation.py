"""Cada centavo com origem e destino (GD 2026-12-30, 3.1 e 3.2), e o diagnóstico de um mundo pequeno (3.3, 3.4, 4 e 5)."""
import json

from bots import circulation as c, diagnostics, population, rehearsal, scenario, shocks
from bots.tests.test_monitor import CONFIG
from companies.tests.base import CompanyTestCase
from core.models import WorldClock
from django.test import SimpleTestCase
from ledger import services as ledger
from ledger.constants import AccountKind, Nature
from ledger.models import Account
from ledger.tests.base import fund_account
from players.tests.base import PlayerTestCase


def shot(at, flows=None, **money):
    return {"at": at, "money_by_kind": money, "flows": flows}


class MatrixTests(SimpleTestCase):
    ROWS = [["players", "company:retail", "sale", "", 100, 2], ["company:retail", "company:matrix", "sale", "", 60, 1], ["company:matrix", "players", "wage", "", 30, 3], ["municipalities", "players", "wage", c.SCHOOLS, 7, 1],
            ["players", "municipalities", "tuition", c.SCHOOLS, 9, 1]]

    def test_every_nature_has_exactly_one_class(self):
        self.assertEqual(sorted(c.CLASS_OF), sorted(n.value for n in Nature))
        self.assertEqual(sum(map(len, c.CLASSES.values())), len(c.CLASS_OF))

    def test_what_moves_inside_a_sector_does_not_count_as_kept(self):
        self.assertEqual(c.matrix(self.ROWS)["companies"], {"companies": 60, "players": 30})
        sectors = c.by_sector(self.ROWS)
        self.assertEqual((sectors["companies"]["kept"], sectors["companies"]["inside"]), (70, 60))
        self.assertEqual(c.by_sector(self.ROWS, detailed=True)["company:retail"]["kept"], 40)
        self.assertEqual(sum(s["kept"] for s in sectors.values()), 0)                              # o que um guarda, outro perdeu
        self.assertEqual(c.by_purpose(self.ROWS), {c.SCHOOLS: {"received": 9, "paid": 7}})

    def test_a_missing_cent_is_found_and_named(self):
        flow = [["players", "union", "travel_fee", "", 5, 1]]
        good = [shot(0, player=10, union=0), shot(86_400, flow, player=5, union=5)]
        self.assertEqual((c.reconcile(good)["problems"], c.reconcile(good)["moved_cents"]), ([], 5))
        bad = [good[0], shot(86_400, flow, player=5, union=4)]
        self.assertEqual(c.reconcile(bad)["problems"], [{"window": 1, "at": 86_400, "kind": "union", "residue_cents": -1}])
        self.assertFalse(c.reconcile([good[0], shot(86_400, player=5)])["measured"])                 # relatório antigo, sem fluxos: não medido, e não "sem problema"

    def test_periods_add_up_to_the_whole(self):
        series = [shot(0)] + [shot(int((i + 0.4) * 86_400), self.ROWS) for i in range(10)]
        weekly = c.periods(series, 7)
        self.assertEqual([(w["from_day"], w["to_day"]) for w in weekly], [(1, 7), (8, 14)])
        self.assertEqual(sum(r[4] for w in weekly for r in w["flows"]), 10 * sum(r[4] for r in self.ROWS))


class LedgerFlowTests(CompanyTestCase):
    def test_flows_are_cut_by_order_not_by_the_clock(self):
        """Dois lançamentos no MESMO segundo, um antes e outro depois da foto: cada um cai numa janela só."""
        account, union = ledger.player_account(self.player.pk), ledger.union_account()
        fund_account(account, 10_000)
        first = c.last_seq()
        ledger.transfer(account.pk, union.pk, 300, Nature.TRAVEL_FEE, key="a", reference_kind="travel", reference_id="1")
        middle = c.last_seq()
        ledger.transfer(account.pk, union.pk, 200, Nature.TRAVEL_FEE, key="b", reference_kind="travel", reference_id="2")
        self.assertEqual([r[4] for r in c.flows(first, middle)], [300])
        self.assertEqual([r[4] for r in c.flows(middle)], [200])
        self.assertEqual(c.flows(first)[0][:4], ["players", "union", "travel_fee", ""])


class SmallWorldTests(PlayerTestCase):
    def test_a_small_world_closes_to_the_cent_and_explains_itself(self):
        WorldClock.load()
        WorldClock.objects.update(world_processed_until=self.clk.now())
        run = population.start_run("contas", target_population=22, creation_interval_real_seconds=1, global_seed=2)
        scenario.apply(run, CONFIG)
        run.refresh_from_db()
        state = rehearsal.fresh_state(run)
        report = rehearsal.rehearse(run, days=2.2, step_seconds=3600, state=state, planned=shocks.parse([{"kind": "city_drain", "day": 1, "percent": 10}]))
        self.assertEqual(report["reconciliation"]["problems"], [])
        self.assertEqual((report["reconciliation"]["measured"], report["reconciliation"]["unclassified_cents"]), (True, 0))
        self.assertGreater(report["reconciliation"]["moved_cents"], 0)
        d = diagnostics.full(state["series"])
        json.dumps(d, default=str)
        self.assertEqual(sum(s["kept"] for s in d["money_by_sector"].values()), 0)
        self.assertEqual(sum(f["cash"] for f in d["companies"]), sum(Account.objects.filter(kind=AccountKind.COMPANY.value).values_list("balance", flat=True)))
        for f in d["companies"]:
            self.assertEqual(f["net_profit"], f["revenue"] - f["sales_tax"] - f["material_sold"] - f["wages"] - f["owner_salary"] - f["fees"])
        for p in d["players"]:
            self.assertEqual(p["official_net_worth"], p["balance"] + p["receivables"] - p["debts"])                  # a definição oficial não muda
            self.assertEqual(p["available"] + p["committed"], p["balance"])
        self.assertEqual(sum(r["people"] for r in d["roles"].values()), len(d["players"]))
        self.assertEqual(d["labour"][0]["from_day"], 1)
        for w in d["labour"]:
            self.assertEqual(w["works"], sum(s["works"] for s in w["sectors"].values()))
            self.assertLessEqual(w["top3_share"] or 0, 1)
        for w in d["bread"]:
            if w["final"]["complete"]:
                parts = ("tax", "wages", "owner_salary", "margin", "timing")
                self.assertAlmostEqual(sum(w["final"][k] for k in parts), w["final"]["final_price"], places=1)
