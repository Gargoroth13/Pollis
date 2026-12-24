"""Design 25, primeira fatia: capacidade administrativa, estados, proteção de contratação, fila por categoria e suspensão."""
from decimal import Decimal

from django.test import SimpleTestCase

from companies import capacity, finance, jobs, params, payroll, production, services, stock
from companies.audit import audit_companies
from companies.constants import PositionStatus
from companies.finance import FinancialState as S
from companies.models import FinancialEpisode, OwnerPayrollSuspension, Position
from ledger import obligations
from ledger import services as ledger
from ledger.audit import ledger_metrics
from ledger.constants import CancelKind, Nature
from ledger.models import Obligation
from players import registry
from players.services import sync_player

from .test_wages import WageBase

D = Decimal
DAY = 86_400


class PureTests(SimpleTestCase):
    def test_efficiency_follows_the_square_root_and_never_exceeds_one(self):
        self.assertEqual([capacity.efficiency_for(10, n) for n in (0, 1, 10)], [1, 1, 1])
        self.assertEqual(capacity.efficiency_for(10, 40), D("0.5"))
        self.assertEqual(capacity.efficiency_for(10, 20), D("0.707107"))
        totals = [n * capacity.efficiency_for(10, n) for n in range(1, 200)]
        self.assertEqual(totals, sorted(totals))                       # mais gente nunca produz menos no total (retorno decrescente, não negativo)
        self.assertEqual(params.ADMIN_CAPACITY_PER_STAR, {1: 10, 2: 20, 3: 40, 4: 80, 5: 160})

    def test_the_state_changes_exactly_at_three_seven_and_thirty_days(self):
        self.assertIs(finance.state_for(None, 10 ** 9), S.REGULAR)
        for age, state in ((0, S.DEFAULT), (3 * DAY - 1, S.DEFAULT), (3 * DAY, S.INSOLVENT), (7 * DAY - 1, S.INSOLVENT), (7 * DAY, S.RECOVERY),
                           (30 * DAY - 1, S.RECOVERY), (30 * DAY, S.BANKRUPTCY_DUE)):
            self.assertIs(finance.state_for(1000, 1000 + age), state, age)

    def test_every_nature_has_a_category_and_the_owner_comes_last(self):
        order = [Nature.WAGE, Nature.TAX_SALES, Nature.RENT, Nature.LOAN_REPAYMENT, Nature.OWNER_SALARY]
        self.assertEqual([int(finance.category_of(n)) for n in order], [1, 2, 3, 4, 5])
        for n in Nature:
            self.assertIn(finance.category_of(n), finance.PaymentCategory)


class FinanceBase(WageBase):
    def owe(self, amount, nature=Nature.PENALTY, creditor=None, key=None, day=None):
        creditor = creditor or self.third
        key = key or f"debt:{Obligation.objects.count()}"
        res = obligations.open_obligation(self.firm_account().pk, ledger.player_account(creditor.pk).pk, amount, nature, key=key,
                                          reference_kind="test", reference_id=key, competence_day=day)
        self.assertTrue(res.ok, res)
        return Obligation.objects.get(key=key)

    def drain(self):
        """Esvazia o caixa da empresa por uma compra comum (não é retirada do Dono)."""
        cash = ledger.available_of(self.firm_account().pk)
        if cash:
            self.assertTrue(ledger.transfer(self.firm_account().pk, ledger.player_account(self.third.pk).pk, cash, Nature.SALE, key=f"drain:{self.clk.now()}",
                                            reference_kind="test", reference_id="drain").ok)

    def pay_in(self, cents):
        """Receita nova: roda também o que ficou agendado para depois do commit (a aplicação automática nas dívidas)."""
        with self.captureOnCommitCallbacks(execute=True):
            res = ledger.transfer(ledger.player_account(self.third.pk).pk, self.firm_account().pk, cents, Nature.SALE,
                                  key=f"income:{self.clk.now()}:{cents}", reference_kind="test", reference_id="income")
            self.assertTrue(res.ok, res)

    def refill(self):
        sync_player(self.worker.pk)                    # os dias de espera já passaram; o estado abaixo é o de agora
        self.set_state(self.worker, energy=D(100), nutrition=D(100), health=D(100), burnout=D(0), hospitalized_until=None, health_critical=False)

    def act(self):
        self.refill()
        return registry.execute_action(self.worker.pk, "work", None)

    def left(self, ob):
        ob.refresh_from_db()
        return obligations.remaining(ob)


class StateTests(FinanceBase):
    def test_a_debt_opens_one_episode_and_only_full_payment_ends_it(self):
        self.assertIs(finance.state_of(self.firm), S.REGULAR)
        self.drain()
        start = self.clk.now()
        ob = self.owe(5_000)
        self.assertIs(finance.state_of(self.firm), S.DEFAULT)
        self.clk.advance(days=3)
        self.assertIs(finance.state_of(self.firm), S.INSOLVENT)
        self.pay_in(4_999)                                                 # parcial: não reinicia o prazo
        self.assertEqual((self.left(ob), finance.default_since(self.firm)), (1, start))
        self.assertIs(finance.state_of(self.firm), S.INSOLVENT)
        self.pay_in(1)
        self.assertIs(finance.state_of(self.firm), S.REGULAR)
        episode = FinancialEpisode.objects.get(company_id=self.firm)
        self.assertEqual((episode.started_at, episode.ended_at), (start, self.clk.now()))

    def test_replacing_an_old_debt_by_a_new_one_does_not_restart_the_clock(self):
        self.drain()
        start = self.clk.now()
        old = self.owe(5_000)
        self.clk.advance(days=2)
        new = self.owe(5_000)
        self.assertTrue(obligations.cancel_obligation(old.pk, "renegociada", kind=CancelKind.SUBSTITUTION, replaced_by=new.pk).ok)
        self.assertEqual(finance.default_since(self.firm), start)
        self.clk.advance(days=1)
        self.assertIs(finance.state_of(self.firm), S.INSOLVENT)

    def test_a_debt_cancelled_by_mistake_leaves_no_trace_in_the_clock(self):
        self.drain()
        wrong = self.owe(5_000)
        self.clk.advance(days=2)
        later = self.clk.now()
        self.owe(100)
        self.assertTrue(obligations.cancel_obligation(wrong.pk, "lançada em duplicidade").ok)
        self.assertEqual(finance.default_since(self.firm), later)                  # vale a mais antiga que ainda existe
        self.assertIs(finance.state_of(self.firm), S.DEFAULT)

    def test_reopening_the_same_debt_after_forgiving_it_is_a_disguised_rollover(self):
        self.drain()
        start = self.clk.now()
        def debt(key):
            return obligations.open_obligation(self.firm_account().pk, ledger.player_account(self.third.pk).pk, 700, Nature.RENT, key=key, reference_kind="rent", reference_id="42").detail["obligation_id"]
        old = debt("a")
        self.clk.advance(days=3)
        self.assertTrue(obligations.cancel_obligation(old, "acordo", kind=CancelKind.FORGIVENESS).ok)
        self.assertIs(finance.state_of(self.firm), S.REGULAR)
        debt("b")
        self.assertEqual(finance.default_since(self.firm), start)
        self.assertIs(finance.state_of(self.firm), S.INSOLVENT)

    def test_a_substitution_must_name_the_new_debt_of_the_same_debtor(self):
        self.drain()
        old = self.owe(500)
        self.assertEqual(obligations.cancel_obligation(old.pk, "x", kind=CancelKind.SUBSTITUTION).code, "REPLACEMENT_REQUIRED")
        self.assertEqual(obligations.cancel_obligation(old.pk, "x", replaced_by=old.pk).code, "REPLACEMENT_NOT_ALLOWED")
        self.assertEqual(obligations.cancel_obligation(old.pk, "x", kind=CancelKind.SUBSTITUTION, replaced_by=old.pk).code, "REPLACEMENT_INVALID")

    def test_a_debt_cancelled_before_the_current_episode_does_not_count(self):
        self.drain()
        old = self.owe(5_000)
        obligations.cancel_obligation(old.pk, "perdão do credor")
        self.assertIs(finance.state_of(self.firm), S.REGULAR)
        self.clk.advance(days=10)
        self.owe(100)
        self.assertIs(finance.state_of(self.firm), S.DEFAULT)
        self.assertEqual(FinancialEpisode.objects.filter(company_id=self.firm).count(), 2)

    def test_the_public_status_shows_debts_by_category_without_the_balance(self):
        self.drain()
        self.owe(700, Nature.WAGE)
        self.owe(300, Nature.RENT)
        status = finance.public_status(self.firm)
        self.assertEqual((status["state"], status["late_wages"], status["overdue"]["contracts"], status["overdue_total"]), ("default", 700, 300, 1_000))
        self.assertEqual(status["next_state_at"], self.clk.now() + 3 * DAY)
        self.assertNotIn("balance", status)

    def test_the_audit_flags_an_episode_that_disagrees_with_the_ledger(self):
        self.drain()
        self.owe(100)
        FinancialEpisode.objects.update(ended_at=self.clk.now())
        self.assertIn("EPISODE_STATE_MISMATCH", {f["code"] for f in audit_companies().findings})
        FinancialEpisode.objects.update(ended_at=None)


class RestrictionTests(FinanceBase):
    def test_hiring_needs_one_day_of_potential_payroll_with_the_new_employee(self):
        # equipe: funcionário (R$ 50 = W) + Dono (R$ 20/dia); o novo também pode custar R$ 50 → R$ 120
        self.assertEqual(int(finance.potential_payroll(self.firm).value), 7_000)
        self.drain()
        self.pay_in(11_999)
        application = self.apply(self.third, self.open(company=self.firm))
        res = jobs.approve_application(self.boss.pk, application)
        self.assertRefused(res, "PAYROLL_CAPACITY_INSUFFICIENT", needed=12_000, available=11_999, missing=1)
        self.pay_in(1)
        self.assertTrue(jobs.approve_application(self.boss.pk, application).ok)

    def test_a_low_wage_is_limited_by_the_works_a_day_allows_not_by_the_cap(self):
        works = finance.max_works_per_day()
        self.assertEqual(works, 44)                                        # (100 + 144 × 5 × 1,1) ÷ 20
        self.assertEqual(finance.potential_daily_pay(self.worker.pk, "worker", 10), 440)
        self.assertEqual(finance.potential_daily_pay(self.worker.pk, "worker", 10_000_000), 5_000)

    def test_default_blocks_hiring_and_an_effective_change_of_production_from_the_first_moment(self):
        application = self.apply(self.third, self.open(company=self.firm))
        self.drain()
        ob = self.owe(100)
        self.assertRefused(jobs.approve_application(self.boss.pk, application), "COMPANY_IN_DEFAULT", state="default", owed=100)
        self.assertRefused(production.set_production(self.boss.pk, self.firm, "cheese"), "COMPANY_IN_DEFAULT")
        self.assertRefused(production.set_production(self.boss.pk, self.firm, "flour"), "ALREADY_PRODUCING")        # mesmo produto: sem efeito
        self.assertTrue(self.act().ok)                                               # inadimplente ainda produz
        obligations.cancel_obligation(ob.pk, "x")
        self.pay_in(100_000)
        self.assertTrue(production.set_production(self.boss.pk, self.firm, "cheese").ok)

    def test_an_insolvent_company_stops_work_and_owner_pay_but_can_still_recover(self):
        self.drain()
        self.owe(100)
        self.clk.advance(days=3)
        self.refill()
        self.audit_companies_at_end = False                       # a folha é chamada fora do tick do mundo
        energy = self.player_energy()
        res = self.act()
        self.assertEqual((res.ok, res.code), (False, "COMPANY_INSOLVENT"))
        self.assertEqual(self.player_energy(), energy)
        flour = stock.credit_stock(self.firm, "wheat", 1, origin="t", key="late", reference_kind="t", reference_id="1")
        self.assertTrue(flour.ok)                                                   # comprar/receber estoque segue possível
        day = payroll.competence_day_of(self.clk.now())
        payroll.run_daily_payroll(self.clk.now())
        self.assertTrue(OwnerPayrollSuspension.objects.filter(company_id=self.firm, competence_day=day).exists())
        self.assertFalse(Obligation.objects.filter(debtor=self.firm_account(), nature=Nature.OWNER_SALARY.value, competence_day=day).exists())
        with self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(services.fund_company(self.boss.pk, self.firm, 50_000).ok)    # o aporte quita sozinho
        self.assertIs(finance.state_of(self.firm), S.REGULAR)
        self.assertTrue(self.act().ok)

    def player_energy(self):
        self.worker.refresh_from_db()
        return self.worker.energy

    def test_the_owner_of_an_insolvent_company_cannot_found_another(self):
        self.drain()
        self.owe(100)
        self.assertTrue(services.found_company(self.boss.pk, "retail", "Ainda pode", 0).ok)          # só inadimplente
        self.clk.advance(days=3)
        self.assertRefused(services.found_company(self.boss.pk, "retail", "Loja", 0), "OWNER_COMPANY_INSOLVENT", company=self.firm)
        self.assertTrue(services.found_company(self.third.pk, "retail", "De outro", 0).ok)


class QueueTests(FinanceBase):
    def test_new_cash_pays_by_category_then_by_age_and_conserves_money(self):
        self.drain()
        owner = self.owe(100, Nature.OWNER_SALARY, self.boss, day=1)
        loan = self.owe(100, Nature.LOAN_REPAYMENT, day=1)
        rent = self.owe(100, Nature.RENT, day=2)
        wage_new = self.owe(100, Nature.WAGE, self.worker, day=9)
        wage_old = self.owe(100, Nature.WAGE, self.worker, day=8)
        total = ledger_metrics()["in_circulation"]
        for paid in ([wage_old], [wage_old, wage_new], [wage_old, wage_new, rent], [wage_old, wage_new, rent, loan], [wage_old, wage_new, rent, loan, owner]):
            self.clk.advance(seconds=1)
            self.pay_in(100)
            self.assertEqual([o.pk for o in (wage_old, wage_new, rent, loan, owner) if self.left(o) == 0], [o.pk for o in paid])
        self.assertEqual((ledger_metrics()["in_circulation"], self.firm_money()), (total, 0))
        self.assertIs(finance.state_of(self.firm), S.REGULAR)

    def test_a_new_wage_goes_ahead_of_an_older_contract_debt_but_not_of_an_older_wage(self):
        self.drain()
        rent = self.owe(1_000, Nature.RENT, day=1)
        self.pay_in_without_applying(2_000)
        out = self.act().detail["hooks"][payroll.WAGE_HOOK]
        self.assertEqual((out["paid"], self.left(rent)), (2_000, 1_000))
        old = self.owe(500, Nature.WAGE, self.third, day=1)
        self.pay_in_without_applying(2_000)
        out = self.act().detail["hooks"][payroll.WAGE_HOOK]
        self.assertEqual((self.left(old), out["paid"], out["pending"], self.left(rent)), (0, 0, 2_000, 1_000))

    def pay_in_without_applying(self, cents):
        self.clk.advance(seconds=1)
        self.assertTrue(ledger.transfer(ledger.player_account(self.third.pk).pk, self.firm_account().pk, cents, Nature.SALE,
                                        key=f"raw:{self.clk.now()}", reference_kind="test", reference_id="raw").ok)

    def test_players_and_governments_keep_the_chronological_order(self):
        a, b = ledger.player_account(self.boss.pk).pk, ledger.player_account(self.third.pk).pk
        cash = ledger.available_of(a)
        ledger.transfer(a, b, cash, Nature.SALE, key="empty", reference_kind="t", reference_id="1")
        for n, (nature, day) in enumerate(((Nature.LOAN_REPAYMENT, 1), (Nature.TAX_SALES, 2))):
            self.assertTrue(obligations.open_obligation(a, b, 100, nature, key=f"p{n}", reference_kind="t", reference_id=str(n), competence_day=day).ok)
        ledger.transfer(b, a, 100, Nature.SALE, key="back", reference_kind="t", reference_id="1")
        paid = obligations.settle_obligations(a, batch_key="x").detail["paid"]
        self.assertEqual([p["competence_day"] for p in paid], [1])


class CapacityTests(FinanceBase):
    def crowd(self, n):
        """Funcionários além da capacidade, criados direto (o assunto é a eficiência, não o mural)."""
        now = self.clk.now()
        for i in range(n):
            Position.objects.create(company_id=self.firm, kind="worker", salary=1, holder=self.new_player(f"crowd{i}"),
                                    status=PositionStatus.FILLED.value, created_at=now, hired_at=now)
        self.audit_companies_at_end = False

    def test_production_loses_efficiency_beyond_the_capacity_and_the_wage_does_not(self):
        self.crowd(9)                                                         # 10 funcionários = C de 1★
        full = self.act().detail["hooks"]
        self.assertEqual(full[production.ACTION_HOOK]["per_work"].step("administrative_efficiency").amount, 1)
        now = self.clk.now()
        for i in range(30):
            Position.objects.create(company_id=self.firm, kind="worker", salary=1, holder=self.new_player(f"more{i}"),
                                    status=PositionStatus.FILLED.value, created_at=now, hired_at=now)
        half = self.act().detail["hooks"]
        self.assertEqual(half[production.ACTION_HOOK]["per_work"].step("administrative_efficiency").amount, D("0.5"))
        self.assertEqual(half[payroll.WAGE_HOOK]["recognized"], full[payroll.WAGE_HOOK]["recognized"])
