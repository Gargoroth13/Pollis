"""Dívida pública (P1.09c; 09 §19-23, 24 §24.15): emitir, comprar, vencer, atrasar e quitar."""
from decimal import Decimal
from unittest import mock

from budget import bonds, fiscal, params
from budget.constants import Level
from budget.models import Bond
from ledger import services as ledger
from ledger.constants import Nature
from ledger.models import Entry, Obligation
from ledger.tests.base import fund_account
from players import registry

from .base import DAY, BudgetBase


class BondBase(BudgetBase):
    def setUp(self):
        super().setUp()
        for name, value in (("BOND_MAX_INTEREST_RATE", Decimal("0.5")), ("BOND_MAX_TERM_DAYS", 360)):              # valores SÓ de teste: o design ainda não os dá (D-19)
            p = mock.patch.object(params, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.city = {"level": "municipality", "id": self.city_a.pk}
        self.treasury = self.acct(Level.MUNICIPALITY, self.city_a.pk)
        fund_account(ledger.player_account(self.other.pk), 100_000)

    def do(self, player, action, **target):
        return registry.execute_action(player.pk, action, target)

    def issue(self, principal=50_000, rate="0.1", days=10):
        return self.do(self.mayor, "issue_bond", government=self.city, principal_cents=principal, interest_rate=rate, term_days=days)

    def bought(self, **kw):
        bond = self.issue(**kw).detail["bond"]
        self.assertTrue(self.do(self.other, "buy_bond", bond=bond).ok)
        return bond

    def pass_days(self, n):
        self.clk.set(self.clk.now() + n * DAY)
        return bonds.run_daily(self.clk.now())

    def cash(self, account):
        return ledger.balance_of(account.pk)


class BondTests(BondBase):
    def test_without_approved_limits_nothing_is_issued(self):
        with mock.patch.object(params, "BOND_MAX_INTEREST_RATE", None):
            self.assertEqual(self.issue().code, "PARAM_UNSPECIFIED")
        self.assertFalse(Bond.objects.exists())

    def test_the_buyer_lends_existing_money_and_gets_it_back_with_interest(self):
        fund_account(self.treasury, 10_000)
        mine = ledger.player_account(self.other.pk)
        bond = self.bought()
        self.assertEqual((self.cash(mine), self.cash(self.treasury)), (50_000, 60_000))
        self.pass_days(9)
        self.assertEqual(Bond.objects.get().status, "active")                       # antes do vencimento nada é pago
        self.pass_days(1)
        self.assertEqual((self.cash(mine), self.cash(self.treasury)), (105_000, 5_000))
        self.assertEqual(Bond.objects.get(pk=bond).status, "redeemed")
        self.assertEqual({e.nature: e.amount for e in Entry.objects.filter(reference_kind="public_bond")},
                         {Nature.BOND_PURCHASE.value: 50_000, Nature.BOND_INTEREST.value: 5_000, Nature.BOND_REDEMPTION.value: 50_000})

    def test_a_government_without_cash_goes_overdue_pays_what_it_can_and_cannot_borrow_again(self):
        bond = self.bought()
        self.assertTrue(ledger.transfer(self.treasury.pk, ledger.player_account(self.president.pk).pk, 40_000, Nature.PUBLIC_WORKS_PAYMENT, key="gasto", reference_kind="t", reference_id=1).ok)
        self.pass_days(10)
        b = Bond.objects.get(pk=bond)
        self.assertEqual((b.status, self.cash(self.treasury)), ("overdue", 0))
        self.assertEqual(sum(o.amount_due - o.amount_paid for o in Obligation.objects.filter(status="open")), 45_000)       # nenhum centavo criado: o resto fica devido
        self.assertEqual(self.issue().code, "BOND_OVERDUE")
        fund_account(self.treasury, 45_000)
        self.pass_days(1)
        self.assertEqual(Bond.objects.get(pk=bond).status, "redeemed")
        self.assertEqual(self.cash(ledger.player_account(self.other.pk)), 105_000)
        self.assertTrue(self.issue().ok)

    def test_only_the_office_holder_issues_and_a_bond_is_sold_once(self):
        res = self.do(self.other, "issue_bond", government=self.city, principal_cents=1, interest_rate="0", term_days=1)
        self.assertEqual(res.code, "NOT_OFFICE_HOLDER")
        bond = self.bought()
        self.assertEqual(self.do(self.other, "buy_bond", bond=bond).code, "BOND_NOT_OFFERED")
        self.assertEqual(self.do(self.mayor, "withdraw_bond", bond=bond).code, "BOND_NOT_OFFERED")                  # vendido não se retira
        second = self.issue().detail["bond"]
        self.assertTrue(self.do(self.mayor, "withdraw_bond", bond=second).ok)
        self.assertEqual(self.do(self.other, "buy_bond", bond=second).code, "BOND_NOT_OFFERED")
        rich = self.issue(principal=10 ** 9).detail["bond"]
        self.assertEqual(self.do(self.other, "buy_bond", bond=rich).code, "INSUFFICIENT_FUNDS")

    def test_limits_and_bad_values(self):
        for change, code in (({"rate": "0.6"}, "INVALID_INTEREST_RATE"), ({"rate": 0.1}, "INVALID_INTEREST_RATE"), ({"rate": "-1"}, "INVALID_INTEREST_RATE"), ({"rate": "NaN"}, "INVALID_INTEREST_RATE"),
                             ({"days": 0}, "INVALID_TERM"), ({"days": 361}, "INVALID_TERM"), ({"principal": 0}, "INVALID_PARAMS"), ({"principal": True}, "INVALID_PARAMS")):
            self.assertEqual(self.issue(**change).code, code, change)

    def test_a_bond_is_financing_not_revenue_and_its_interest_counts_in_the_ceiling(self):
        self.clk.set(self.clk.now() + 40 * DAY)                                          # o teto só vale com 30 dias de história
        self.assertEqual(self.issue().code, "DEFICIT_CEILING")                           # sem receita, nem os juros cabem
        self.assertTrue(self.issue(rate="0").ok)                                         # sem juros não há despesa nova
        self.assertTrue(self.do(self.other, "buy_bond", bond=Bond.objects.get().pk).ok)
        view = fiscal.fiscal_view(Level.MUNICIPALITY, self.city_a.pk)
        self.assertEqual((view["rolling_30_days"]["revenue"], view["public_debt"]["principal_cents"]), (0, 50_000))

    def test_splitting_an_issue_does_not_dodge_the_ceiling(self):
        with mock.patch.object(fiscal, "deficit_check") as check:
            check.return_value.allowed = True
            self.issue()
            self.issue()
            self.assertEqual([amount for _, amount in check.call_args.args[2]], [5_000, 5_000])

    def test_the_daily_run_is_idempotent(self):
        fund_account(self.treasury, 10_000)
        self.bought()
        self.pass_days(10)
        entries = Entry.objects.count()
        bonds.run_daily(self.clk.now())
        self.assertEqual(Entry.objects.count(), entries)
