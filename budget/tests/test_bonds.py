"""Dívida pública (P1.09c; 09 §19-23, 24 §24.15): emitir, comprar, vencer, atrasar e quitar."""
from decimal import Decimal
from unittest import mock

from budget import bonds, debt, fiscal, params
from budget.constants import Level
from budget.models import Bond, FiscalDefault
from ledger import services as ledger
from ledger.constants import Nature
from ledger.models import Entry, Obligation
from ledger.tests.base import fund_account
from players import registry

from .base import DAY, BudgetBase


class BondBase(BudgetBase):
    real_limits = False

    def setUp(self):
        super().setUp()
        if not self.real_limits:                                              # o ciclo de vida do título, sem os limites (que têm os testes deles)
            for target, name, value in ((params, "bond_max_rate", lambda days: Decimal("0.5")), (params, "bond_max_term", lambda: 360), (params, "BOND_MIN_TERM_DAYS", 1),
                                        (params, "BOND_OFFER_SECONDS", 0), (debt, "limit_refusal", lambda *a: None)):
                p = mock.patch.object(target, name, value)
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


class LimitTests(BondBase):
    """Mandato de 2026-12-27, 6.1 a 6.5: a lei dá os tetos, a receita de 90 dias dá a capacidade."""

    real_limits = True

    def test_a_government_without_revenue_cannot_borrow_and_missing_days_count_as_zero(self):
        self.assertEqual(self.issue(1_000, "0", 30).code, "DEBT_LIMIT")
        self.earn(self.treasury, 90_000)                                       # um dia de receita: 90.000 / 90 × 30 = 30.000; 20% = 6.000
        self.assertEqual(int(debt.room(Level.MUNICIPALITY, self.city_a.pk).value), 6_000)
        self.assertEqual(self.issue(6_001, "0", 30).code, "DEBT_LIMIT")
        self.assertTrue(self.issue(5_000, "0.05", 30).ok)
        self.assertEqual(int(debt.room(Level.MUNICIPALITY, self.city_a.pk).value), 6_000 - 5_250)       # o que está à venda já ocupa o limite

    def test_a_bot_in_office_finds_issues_that_the_rules_accept(self):
        """O enumerador só roda quando há limite, o que nenhum ensaio curto alcança: antes ele misturava float com Decimal e quebrava a decisão do Bot."""
        from types import SimpleNamespace
        from bots import targets
        with mock.patch.object(debt, "room", lambda level, ident: SimpleNamespace(value=Decimal(1_000_000))), mock.patch.object(debt, "limit_refusal", lambda *a: None):
            found = targets._issue_bond(SimpleNamespace(mandate=SimpleNamespace(office="mayor", territory=self.city_a.pk)))
            self.assertEqual(len(found), 3)
            res = registry.execute_action(self.mayor.pk, "issue_bond", found[0])
        self.assertTrue(res.ok, res)
        for t in found:
            self.assertLessEqual(t["principal_cents"] * (1 + Decimal(t["interest_rate"])), 1_000_000)

    def test_mandatory_spending_shrinks_the_capacity(self):
        self.earn(self.treasury, 90_000)
        self.spend(self.treasury, 81_000, nature=Nature.PENALTY)
        left = debt.room(Level.MUNICIPALITY, self.city_a.pk)
        self.assertEqual(int(left.value), 3_000)                               # sobra 10% da receita: menos do que os 20% da lei
        self.assertIn("payment_capacity", {s["key"] for s in left.to_dict()["steps"]})

    def test_interest_follows_the_term_and_both_have_a_legal_ceiling(self):
        self.earn(self.treasury, 900_000)
        self.assertEqual(self.issue(1_000, "0.050001", 30).code, "INVALID_INTEREST_RATE")
        self.assertTrue(self.issue(1_000, "0.1", 60).ok)
        self.assertEqual({self.issue(1_000, "0", d).code for d in (6, 61)}, {"INVALID_TERM"})

    def test_the_offer_stays_a_day_in_public_and_the_ruler_cannot_buy_it(self):
        self.earn(self.treasury, 900_000)
        bond = self.issue(1_000, "0", 30).detail["bond"]
        self.assertEqual(self.do(self.other, "buy_bond", bond=bond).code, "BOND_OFFER_TOO_RECENT")
        self.go_days(1)
        fund_account(ledger.player_account(self.mayor.pk), 5_000)
        self.assertEqual(self.do(self.mayor, "buy_bond", bond=bond).code, "OWN_GOVERNMENT_BOND")
        self.holders[(Level.MUNICIPALITY, self.city_a.pk)] = self.governor.pk       # deixou o cargo: pode, e a ligação aparece
        self.assertTrue(self.do(self.mayor, "buy_bond", bond=bond).ok)
        self.assertTrue(bonds.view(Bond.objects.get())["holder_is_issuer"])


class DefaultTests(BondBase):
    def broke(self):
        """O Prefeito endivida, gasta tudo e passa o cargo; o título vence com outro no lugar dele."""
        self.bought()
        self.spend(self.treasury, 50_000)
        self.holders[(Level.MUNICIPALITY, self.city_a.pk)] = self.governor.pk
        self.pass_days(10)

    def test_default_blocks_new_debt_and_postponable_spending_and_records_who_did_what(self):
        self.broke()
        row = FiscalDefault.objects.get()
        self.assertEqual((row.manager_id, row.contractors, row.ended_at), (self.governor.pk, {str(self.mayor.pk): 55_000}, None))
        self.assertEqual(debt.discretionary_refusal(Level.MUNICIPALITY, self.city_a.pk).code, "GOVERNMENT_IN_DEFAULT")
        self.assertIsNone(debt.discretionary_refusal(Level.UNION, 0))
        from history.models import NewsItem
        self.assertEqual(NewsItem.objects.filter(template_key="economy.government_default").count(), 1)
        self.pass_days(1)
        self.assertEqual(FiscalDefault.objects.count(), 1)                    # um episódio, uma notícia
        self.earn(self.treasury, 60_000)
        self.pass_days(1)
        self.assertIsNotNone(FiscalDefault.objects.get().ended_at)
        self.assertIsNone(debt.default_since(Level.MUNICIPALITY, self.city_a.pk))
        self.assertEqual(debt.history(Level.MUNICIPALITY, self.city_a.pk)[0]["contractors"], {self.mayor.pk: 55_000})

    def test_a_state_in_default_does_not_make_voluntary_transfers(self):
        from ledger import obligations
        state = self.st()
        obligations.open_obligation(state.pk, ledger.player_account(self.other.pk).pk, 100, Nature.PENALTY, key="multa", reference_kind="t", reference_id=1, at=self.clk.now(), competence_day=self.day_of_now())
        self.assertIsNone(debt.default_since(Level.STATE, self.state.pk))        # três dias de tolerância
        self.go_days(3)
        fund_account(state, 100_000)
        self.assertEqual(self.do(self.governor, "budget_transfer", **self.to_city(10)).code, "GOVERNMENT_IN_DEFAULT")


class FiscalRecordTests(BondBase):
    """6.3: contratar e administrar são responsabilidades separadas, e o histórico atravessa os mandatos."""

    def test_the_one_who_borrowed_and_the_one_in_charge_answer_for_different_things(self):
        from budget import record
        from politics.models import Mandate
        now = self.clk.now()
        first = Mandate.objects.create(office="mayor", territory=self.city_a.pk, holder=self.mayor, kind="election", started_at=now - DAY, term_ends_at=now + 90 * DAY, consecutive=1)
        self.bought()
        self.pass_days(1)
        Mandate.objects.filter(pk=first.pk).update(ended_at=self.clk.now(), end_reason="resigned")
        self.clk.advance(seconds=1)
        second = Mandate.objects.create(office="mayor", territory=self.city_a.pk, holder=self.governor, kind="election", started_at=self.clk.now(), term_ends_at=now + 90 * DAY, consecutive=1)
        self.holders[(Level.MUNICIPALITY, self.city_a.pk)] = self.governor.pk
        self.spend(self.treasury, 50_000)
        self.pass_days(10)
        old, new = record.of_player(self.mayor.pk)[0], record.of_player(self.governor.pk)[0]
        self.assertEqual((old["contracted_cents"], old["inherited_cents"], old["left_cents"]), (55_000, 0, 55_000))
        self.assertEqual((new["contracted_cents"], new["inherited_cents"], new["left_cents"]), (0, 55_000, 55_000))
        self.assertEqual((old["defaults"], len(old["defaults_after"]), old["defaults_after"][0]["own_cents"]), ([], 1, 55_000))
        self.assertEqual((len(new["defaults"]), new["defaults"][0]["own_cents"]), (1, 0))
        self.assertEqual([r["mandate"] for r in record.of_government(Level.MUNICIPALITY, self.city_a.pk)], [second.pk, first.pk])
