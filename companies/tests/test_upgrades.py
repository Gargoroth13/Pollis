"""Melhoria de estrela (D-01), renúncia ao salário do Dono (D-11) e taxa de troca de produção (D-03)."""
from unittest import mock

from companies import params, payroll, production, upgrades
from companies.audit import audit_companies
from companies.models import Company, CompanyUpgrade, OwnerPayRenunciation, ProductionChange
from companies.services import company_account, fund_company
from core import experimental, ticks
from ledger import services as ledger
from ledger.constants import Nature
from ledger.models import Entry, Obligation
from players import registry

from .test_finance import FinanceBase


class UpgradeTests(FinanceBase):
    """`properties` pede prédio de 2★ em diante; aqui a porta é neutra e o teste dela está em `properties`."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch("companies.gates._stars_gates", {})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cost = Company.objects.get(pk=self.firm).founding_cost

    def rich(self, cents):
        self.fund(self.boss, cents // 100 + 1)
        self.assertTrue(fund_company(self.boss.pk, self.firm, cents).ok)

    def up(self, player=None, company=None):
        return registry.execute_action((player or self.boss).pk, "upgrade_company", {"company": company or self.firm})

    def test_each_star_costs_the_approved_share_of_the_founding_cost_and_goes_to_the_union(self):
        self.rich(self.cost * 8)
        for stars, rate in ((2, "0.5"), (3, 1), (4, 2), (5, 4)):
            union, cash = self.union(), ledger.balance_of(company_account(self.firm).pk)
            res = self.up()
            self.assertTrue(res.ok, res)
            price = int(self.cost * float(rate))
            self.assertEqual((res.detail["stars"], res.detail["cost"]), (stars, price))
            self.assertEqual((self.union() - union, cash - ledger.balance_of(company_account(self.firm).pk)), (price, price))
        self.assertEqual(self.up().code, "MAX_STARS")
        self.assertEqual(Entry.objects.filter(nature=Nature.COMPANY_UPGRADE.value).count(), 4)
        self.assertTrue(audit_companies().ok, audit_companies().findings)
        steps = upgrades.progression()
        self.assertEqual([(s["stars"], s["companies"], s["largest_owner_share"]) for s in steps], [(2, 1, 1.0), (3, 1, 1.0), (4, 1, 1.0), (5, 1, 1.0)])

    def test_refusals_cost_nothing(self):
        self.drain()
        res = self.up()
        self.assertRefused(res, "INSUFFICIENT_FUNDS", required=self.cost // 2, available=0, stars=2)
        self.assertRefused(self.up(self.worker), "NOT_OWNER")
        self.owe(100)
        self.assertRefused(self.up(), "COMPANY_IN_DEFAULT")
        self.assertRefused(registry.execute_action(self.boss.pk, "upgrade_company", {"company": "x"}), "INVALID_PARAMS")
        self.assertFalse(CompanyUpgrade.objects.exists())
        self.assertEqual(Company.objects.get(pk=self.firm).stars, 1)

    def test_a_star_without_a_payment_is_an_audit_finding(self):
        Company.objects.filter(pk=self.firm).update(stars=3)
        self.assertIn("STARS_WITHOUT_UPGRADE", {f["code"] for f in audit_companies().findings})
        Company.objects.filter(pk=self.firm).update(stars=1)


class RenunciationTests(FinanceBase):
    def renounce(self, player=None):
        return registry.execute_action((player or self.boss).pk, "renounce_owner_pay", {"company": self.firm})

    def next_day(self):
        self.clk.advance(days=1)
        ticks.advance_world()

    def owner_debts(self):
        return Obligation.objects.filter(nature=Nature.OWNER_SALARY.value, debtor=self.firm_account()).count()

    def test_only_future_pay_stops_and_the_old_debt_stays(self):
        self.drain()
        self.next_day()
        debts = self.owner_debts()
        self.assertGreater(debts, 0)
        res = self.renounce()
        self.assertTrue(res.ok, res)
        self.assertGreater(res.detail["still_owed"], 0)
        self.next_day()
        self.next_day()
        self.assertEqual(self.owner_debts(), debts)                                 # nenhuma nova, e as antigas não somem
        self.assertEqual(Obligation.objects.filter(nature=Nature.OWNER_SALARY.value, debtor=self.firm_account(), status="open").count(), debts)
        self.assertRefused(self.renounce(), "ALREADY_RENOUNCED")
        self.assertTrue(audit_companies().ok, audit_companies().findings)

    def test_the_potential_payroll_no_longer_counts_the_owner_and_others_are_untouched(self):
        from companies import finance
        before = int(finance.potential_payroll(self.firm).value)
        self.assertTrue(self.renounce().ok)
        self.assertEqual(before - int(finance.potential_payroll(self.firm).value), OwnerPayRenunciation.objects.get().salary_then)
        self.assertTrue(self.act().ok)                                              # o funcionário continua a trabalhar e a receber

    def test_only_the_owner_can_and_only_with_something_to_renounce(self):
        self.assertRefused(self.renounce(self.worker), "NOT_OWNER")
        with mock.patch.object(payroll, "renunciation_refusal", wraps=payroll.renunciation_refusal):
            self.assertRefused(registry.execute_action(self.boss.pk, "renounce_owner_pay", {"company": 10 ** 9}), "COMPANY_NOT_FOUND")


class ProductionFeeTests(FinanceBase):
    def change(self, product):
        return registry.execute_action(self.boss.pk, "set_production", {"company": self.firm, "product": product})

    def test_without_a_recipient_the_change_is_free_and_recorded_as_such(self):
        self.assertTrue(self.change("cheese").ok)
        self.assertEqual(ProductionChange.objects.order_by("-id").first().cost, 0)
        self.assertFalse(Entry.objects.filter(nature=Nature.PRODUCTION_CHANGE_FEE.value).exists())

    def test_with_a_recipient_an_effective_change_costs_one_percent_and_the_same_product_costs_nothing(self):
        fee = Company.objects.get(pk=self.firm).founding_cost // 100
        with experimental.experiment({production.FEE_PARAM: "union"}):
            self.assertRefused(self.change("flour"), "ALREADY_PRODUCING")
            union = self.union()
            self.assertTrue(self.change("cheese").ok)
            self.assertEqual(self.union() - union, fee)
            self.assertEqual(ProductionChange.objects.order_by("-id").first().cost, fee)
            self.clk.advance(seconds=params.COOLDOWN_SECONDS)
            self.drain()
            self.assertRefused(self.change("flour"), "INSUFFICIENT_FUNDS", required=fee, available=0)
        self.assertEqual(Entry.objects.filter(nature=Nature.PRODUCTION_CHANGE_FEE.value).count(), 1)
