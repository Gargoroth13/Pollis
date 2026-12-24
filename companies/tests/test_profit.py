"""Distribuição de lucros (design/02, complemento D): lucro auditável, reservas preservadas, imposto na fonte, só empresa regular."""
from companies import finance, params, profit
from companies.audit import audit_companies
from companies.models import CompaniesImmutableError, ProfitDistribution
from contracts import services as contracts
from ledger import obligations
from ledger import services as ledger
from ledger.audit import ledger_metrics
from ledger.constants import Nature
from ledger.models import RemunerationCounter
from players import registry

from .test_finance import FinanceBase

RESERVE = 7 * 7_000           # 7 dias × (funcionário R$ 50 + Dono R$ 20)


class ProfitTests(FinanceBase):
    def limit(self):
        return int(profit.distributable(self.firm).value)

    def test_contributed_capital_is_never_profit(self):
        self.assertGreater(self.firm_money(), 0)                       # R$ 1.000 aportados pelo Dono
        self.assertEqual((profit.operating_result(self.firm), self.limit()), ((0, 0), 0))
        res = profit.distribute_profit(self.boss.pk, self.firm, 1)
        self.assertRefused(res, "PROFIT_NOT_DISTRIBUTABLE", distributable=0)

    def test_revenue_minus_expenses_is_distributed_with_income_tax_withheld_at_source(self):
        self.pay_in(30_000)
        self.act()                                                     # salário bruto R$ 20 é despesa (líquido + imposto)
        self.assertEqual((profit.operating_result(self.firm), self.limit()), ((30_000, 2_000), 28_000))
        boss, union, total = self.money(self.boss), self.union(), ledger_metrics()["in_circulation"]
        res = profit.distribute_profit(self.boss.pk, self.firm, 10_000)
        self.assertEqual((res.detail["gross"], res.detail["tax"], res.detail["net"]), (10_000, 500, 9_500))
        self.assertEqual((self.money(self.boss) - boss, self.union() - union, ledger_metrics()["in_circulation"]), (9_500, 500, total))
        self.assertEqual((profit.operating_result(self.firm), self.limit()), ((30_000, 2_000), 18_000))      # o imposto retido não vira despesa de novo
        self.assertRefused(profit.distribute_profit(self.boss.pk, self.firm, 18_001), "PROFIT_NOT_DISTRIBUTABLE", distributable=18_000)

    def test_it_does_not_consume_the_salary_limits_of_the_owner(self):
        self.pay_in(100_000)
        self.assertTrue(profit.distribute_profit(self.boss.pk, self.firm, 100_000).ok)       # muito acima de max(W, S)
        self.assertFalse(RemunerationCounter.objects.filter(player_id=self.boss.pk, c_s__gt=0).exists())

    def test_seven_days_of_payroll_and_reserves_stay_in_the_company(self):
        self.drain()                                                   # a compra é despesa: some o capital e nasce prejuízo
        self.pay_in(10_000_000 + RESERVE + 500)
        revenue, expenses = profit.operating_result(self.firm)
        self.assertEqual(expenses, 10_000_000)
        self.assertEqual(self.limit(), RESERVE + 500)                  # aqui o lucro limita
        self.pay_in(10_000_000)
        self.assertTrue(ledger.hold(self.firm_account().pk, 10_000_000, key="h", reference_kind="t", reference_id="1").ok)
        self.assertEqual(self.limit(), 10_000_000 + 500)               # agora o caixa livre menos a folha de 7 dias
        self.assertEqual(profit.distributable(self.firm).step("undistributed_profit").amount, revenue + 10_000_000 - expenses)

    def test_a_company_in_default_distributes_nothing_and_loans_are_not_profit(self):
        self.pay_in(50_000)
        self.drain()
        self.owe(100)
        self.assertRefused(profit.distribute_profit(self.boss.pk, self.firm, 1), "COMPANY_IN_DEFAULT")
        obligations.cancel_obligation(self.last_debt().pk, "x")
        before = profit.operating_result(self.firm)
        self.assertTrue(ledger.transfer(ledger.player_account(self.third.pk).pk, self.firm_account().pk, 5_000, Nature.LOAN_PRINCIPAL, key="loan",
                                        reference_kind="t", reference_id="1").ok)
        self.assertTrue(ledger.transfer(self.firm_account().pk, ledger.player_account(self.third.pk).pk, 1_000, Nature.LOAN_REPAYMENT, key="amort",
                                        reference_kind="t", reference_id="1").ok)
        self.assertEqual(profit.operating_result(self.firm), before)

    def last_debt(self):
        return obligations.open_obligations(self.firm_account().pk)[-1]

    def test_a_reversed_sale_leaves_the_profit(self):
        self.pay_in(40_000)
        from ledger.models import Entry
        sale = Entry.objects.filter(to_account=self.firm_account(), nature=Nature.SALE.value).last()
        self.assertTrue(ledger.reverse(sale.seq, "erro", key="rev").ok)
        self.assertEqual((profit.operating_result(self.firm), self.limit()), ((0, 0), 0))

    def test_what_is_still_to_be_paid_in_running_contracts_is_preserved(self):
        supplier = self.found(self.third, "industrial", "Fornecedor", 0)
        proposal = contracts.propose(self.boss.pk, {
            "type": "supply", "role": "buyer", "proposer": {"kind": "company", "id": self.firm}, "counterparty": {"kind": "company", "id": supplier},
            "terms": {"product": "wheat", "quantity": 10, "unit_price_cents": 1_000}, "frequency": "daily",
            "starts_on": self.day() + 1, "ends_on": self.day() + 3})
        self.assertTrue(proposal.ok, proposal)
        self.assertEqual(profit.commitments_of(self.firm), 0)          # proposta ainda não é compromisso
        self.assertTrue(contracts.accept(self.third.pk, proposal.detail["contract"], {"kind": "company", "id": supplier}).ok)
        self.assertEqual((profit.commitments_of(self.firm), profit.commitments_of(supplier)), (30_000, 0))

    def day(self):
        from ledger.money import competence_day_of
        return competence_day_of(self.clk.now())

    def test_only_the_owner_and_only_valid_amounts_through_the_shared_registry(self):
        self.pay_in(30_000)
        target = {"company": self.firm, "amount_cents": 1_000}
        self.assertEqual(registry.execute_action(self.worker.pk, "distribute_profit", target).code, "NOT_OWNER")
        for bad in (0, -1, True, "1"):
            self.assertEqual(registry.execute_action(self.boss.pk, "distribute_profit", {**target, "amount_cents": bad}).code, "INVALID_AMOUNT")
        self.assertEqual(registry.execute_action(self.boss.pk, "distribute_profit", {"company": 10 ** 9, "amount_cents": 1}).code, "COMPANY_NOT_FOUND")
        self.assertTrue(registry.execute_action(self.boss.pk, "distribute_profit", target).ok)

    def test_the_record_is_immutable_and_the_audit_recomputes_the_profit(self):
        self.pay_in(30_000)
        self.assertTrue(profit.distribute_profit(self.boss.pk, self.firm, 20_000).ok)
        row = ProfitDistribution.objects.get()
        with self.assertRaises(CompaniesImmutableError):
            row.save()
        self.assertEqual({f["code"] for f in audit_companies().findings}, set())
        ProfitDistribution.objects.update(gross=1, tax=0)
        self.assertIn("PROFIT_ENTRY_MISMATCH", {f["code"] for f in audit_companies().findings})
        self.audit_companies_at_end = False

    def test_parameters_are_the_approved_ones(self):
        self.assertEqual((params.PROFIT_PAYROLL_RESERVE_DAYS, str(params.INCOME_TAX_RATE)), (7, "0.05"))
        self.assertEqual(int(finance.potential_payroll(self.firm).value) * 7, RESERVE)
