"""Falência, liquidação e cooldown (design/25 §25.5-25.7, F1–F10), do decreto ao arquivamento, com dinheiro e bens conservados."""
from django.test import SimpleTestCase

from catalog.models import Product
from companies import construction, jobs, production, services as company_services, stock
from companies.finance import FinancialState, state_of
from companies.models import Company, ConstructionJob, Position, StockItem
from contracts import services as contracts
from contracts.models import Contract
from insolvency import params, services
from insolvency.audit import audit_insolvency
from procurement.models import PublicStock
from insolvency.models import Bankruptcy, CreditorLoss, InsolvencyImmutableError, LiquidationBid, LiquidationLot
from ledger import obligations
from ledger import services as ledger
from ledger.audit import ledger_metrics
from ledger.constants import Nature, ObligationStatus
from ledger.models import Obligation
from players import registry
from properties.constants import OwnerKind
from properties.tests.base import PropertiesBase
from properties.titles import owner_of_lot

DAY = 86_400


class CooldownTests(SimpleTestCase):
    THIRTY = 30 * DAY

    def test_thirty_days_after_each_conclusion_and_never_while_a_liquidation_is_pending(self):
        f = services.cooldown_from
        self.assertEqual(f([], 100), (0, False))
        self.assertEqual(f([(0, None)], 90 * DAY), (0, True))                                        # pendente: nem começou
        self.assertEqual(f([(0, 10 * DAY)], 10 * DAY), (self.THIRTY, False))
        self.assertEqual(f([(0, 10 * DAY)], 25 * DAY), (15 * DAY, False))
        self.assertEqual(f([(0, 10 * DAY)], 41 * DAY), (0, False))

    def test_a_second_bankruptcy_adds_to_what_is_left_and_freezes_it_until_it_ends(self):
        first, second = (0, 10 * DAY), (20 * DAY, 50 * DAY)                                          # a 2ª decreta com 20 dias restantes
        self.assertEqual(services.cooldown_from([first, (20 * DAY, None)], 49 * DAY), (20 * DAY, True))
        self.assertEqual(services.cooldown_from([first, second], 50 * DAY), (50 * DAY, False))
        self.assertEqual(services.cooldown_from([second, first], 60 * DAY), (40 * DAY, False))       # a ordem das linhas não importa

    def test_the_approved_parameters(self):
        self.assertEqual((params.TRANCHES, params.LIQUIDATION_DAYS, params.COOLDOWN_SECONDS_PER_BANKRUPTCY), (((10, 100), (20, 75), (30, 50)), 30, 30 * DAY))


class InsolvencyBase(PropertiesBase):
    audit_properties_at_end = True
    hiring_on_credit = True

    def setUp(self):
        super().setUp()
        Position.objects.filter(kind="owner").update(salary=0)       # sem salário de Dono: só a dívida criada pelo teste quebra alguém
        self.firm = self.found(self.boss, "industrial", "Moinho", 0)
        self.rich = self.new_player("rich")
        self.fund(self.rich, 1_000_000)
        self.buyer = self.found(self.rich, "industrial", "Compradora", 0)
        self.assertTrue(company_services.fund_company(self.rich.pk, self.buyer, 50_000_000).ok)
        self.assertTrue(stock.credit_stock(self.firm, "wheat", 40, origin="t", key="w", reference_kind="t", reference_id="1").ok)
        self.addCleanup(self._audit_insolvency)

    def _audit_insolvency(self):
        report = audit_insolvency()
        self.assertTrue(report.ok, report.findings)

    def account(self, company=None):
        return company_services.company_account(company or self.firm).pk

    def owe(self, amount, nature=Nature.PENALTY, creditor=None, key="d1"):
        res = obligations.open_obligation(self.account(), ledger.player_account((creditor or self.third).pk).pk, amount, nature, key=key,
                                          reference_kind="t", reference_id=key)
        self.assertTrue(res.ok, res)

    def go(self, day):
        """Leva o mundo, dia a dia, até o dia `day` contado da dívida."""
        self.go_day(self.debt_day + day)

    def break_company(self, debt=1_000_000):
        self.debt_day = 1
        self.go_day(1)
        self.owe(debt)
        for day in range(1, 32):
            self.go(day)
        return Bankruptcy.objects.get(company_id=self.firm)

    def offer(self, lot, amount, player=None, company=None):
        player = player or self.rich
        bidder = {"kind": "company", "id": company or self.buyer} if company is not False else {"kind": "player", "id": player.pk}
        return services.bid(player.pk, {"lot": lot, "bidder": bidder, "amount_cents": amount})

    def status(self, company=None):
        return Company.objects.values_list("status", flat=True).get(pk=company or self.firm)


class DecreeTests(InsolvencyBase):
    def test_bankruptcy_comes_at_thirty_days_and_not_before_and_only_once(self):
        self.debt_day = 1
        self.go_day(1)
        self.owe(1_000_000)
        for day in range(1, 30):
            self.go(day)
        self.assertEqual((self.status(), state_of(self.firm)), ("operating", FinancialState.RECOVERY))
        self.assertFalse(Bankruptcy.objects.exists())
        self.go(30)
        self.go(31)
        b = Bankruptcy.objects.get(company_id=self.firm)
        self.assertEqual((self.status(), b.owner_id, b.deadline_at - b.decreed_at), ("liquidating", self.boss.pk, 30 * DAY))
        self.assertIsNone(services.decree(self.firm, self.clk.now()))
        self.assertEqual(Bankruptcy.objects.count(), 1)

    def test_full_payment_before_the_decree_saves_the_company(self):
        self.debt_day = 1
        self.go_day(1)
        self.owe(1_000)
        for day in range(1, 29):
            self.go(day)
        self.assertTrue(company_services.fund_company(self.boss.pk, self.firm, 1_000).ok)
        for day in range(29, 34):
            self.go(day)
        self.assertEqual((self.status(), state_of(self.firm)), ("operating", FinancialState.REGULAR))
        self.assertFalse(Bankruptcy.objects.exists())

    def test_the_decree_dismisses_ends_contracts_with_their_penalty_and_takes_control_from_the_owner(self):
        worker = self.new_player("w1")
        position = jobs.open_position(self.boss.pk, self.firm, "worker", 1_000, {}).detail["position"]
        application = jobs.apply_to_position(worker.pk, position).detail["application"]
        self.assertTrue(jobs.approve_application(self.boss.pk, application).ok)
        vacancy = jobs.open_position(self.boss.pk, self.firm, "worker", 1_000, {}).detail["position"]
        proposal = contracts.propose(self.boss.pk, {
            "type": "supply", "role": "seller", "proposer": self.company_ref(self.firm), "counterparty": self.company_ref(self.buyer),
            "terms": {"product": "wheat", "quantity": 1, "unit_price_cents": 1_000}, "frequency": "daily", "starts_on": self.day0 + 200, "ends_on": self.day0 + 210,
            "penalty_cents": 5_000})
        self.assertTrue(contracts.accept(self.rich.pk, proposal.detail["contract"], self.company_ref(self.buyer)).ok)
        b = self.break_company()
        self.assertEqual(set(Position.objects.filter(pk__in=(position, vacancy)).values_list("status", flat=True)), {"closed"})
        self.assertEqual(Contract.objects.get(pk=proposal.detail["contract"]).status, "broken")
        penalty = Obligation.objects.get(debtor_id=self.account(), creditor_id=self.account(self.buyer))
        self.assertEqual((penalty.amount_due, b.debts_at_decree), (5_000, 1_005_000))
        for res in (company_services.fund_company(self.boss.pk, self.firm, 1), jobs.open_position(self.boss.pk, self.firm, "worker", 1, {}),
                    production.set_production(self.boss.pk, self.firm, "flour")):
            self.assertRefused(res, "NOT_OWNER")

    def test_the_construction_site_of_a_bankrupt_builder_stops_and_the_lot_goes_to_auction(self):
        lot = self.lot("residential")
        self.sold_to(self.boss, lot, price=300_000, party=self.company_ref(self.build))
        self.assertTrue(construction.start_construction(self.boss.pk, self.build, "low_density_simple", lot.pk).ok)
        self.firm = self.build
        self.assertTrue(ledger.transfer(self.account(), ledger.player_account(self.third.pk).pk, ledger.available_of(self.account()), Nature.SALE, key="drain",
                                        reference_kind="t", reference_id="1").ok)
        self.break_company()
        self.assertEqual(ConstructionJob.objects.get(company_id=self.build).status, "cancelled")
        asset = LiquidationLot.objects.get(land=lot)
        self.assertEqual((asset.reference_cents, asset.reference_source, asset.min_bid_cents), (100_000, "property_parametric", 100_000))          # 20 dias de salário mínimo; os 300.000 pagos não são avaliação (D-12)


class LiquidationTests(InsolvencyBase):
    def test_the_minimum_price_falls_by_phase_and_the_sale_pays_the_creditors_in_order(self):
        self.break_company()
        lot = LiquidationLot.objects.get()
        self.assertEqual((lot.quantity, lot.reference_cents, lot.reference_source, lot.min_bid_cents), (40, 40_000, "base_price", 40_000))
        self.assertRefused(self.offer(lot.pk, 39_999), "BID_TOO_LOW", needed=40_000)
        for day in range(32, 42):
            self.go(day)
        lot.refresh_from_db()
        self.assertEqual((lot.tranche, lot.min_bid_cents, lot.status), (1, 30_000, "open"))
        total = ledger_metrics()["in_circulation"]
        creditor = self.money(self.third)
        self.assertTrue(self.offer(lot.pk, 30_000).ok)
        for day in range(42, 52):
            self.go(day)
        lot.refresh_from_db()
        self.assertEqual((lot.status, stock.quantity_of(self.buyer, "wheat"), stock.quantity_of(self.firm, "wheat")), ("sold", 40, 0))
        self.assertEqual(self.money(self.third) - creditor, 28_500)                                 # R$ 300 menos 5% de imposto sobre vendas
        self.assertEqual(ledger_metrics()["in_circulation"], total)
        b = Bankruptcy.objects.get()
        self.assertEqual((b.status, b.losses, b.returned_to_owner, self.status()), ("closed", 1_000_000 - 28_500, 0, "archived"))
        loss = CreditorLoss.objects.get()
        self.assertEqual((loss.creditor_id, loss.amount), (self.third.pk, b.losses))
        self.assertEqual(Obligation.objects.get(pk=loss.obligation_id).status, ObligationStatus.CANCELLED.value)

    def test_unsold_goods_go_to_the_union_and_unsold_land_to_the_municipality(self):
        land = self.lot("industrial")
        self.sold_to(self.boss, land, price=100_000, party=self.company_ref(self.fund_firm(100_000)))
        self.break_company()
        for day in range(32, 62):
            self.go(day)
        self.assertEqual(set(LiquidationLot.objects.values_list("status", flat=True)), {"public"})
        held = PublicStock.objects.get(account__kind="union", product=Product.objects.get(key="wheat"))
        self.assertEqual((held.quantity, StockItem.objects.filter(company_id=self.firm).count()), (40, 0))
        self.assertEqual(owner_of_lot(land.pk), (OwnerKind.GOVERNMENT, None))
        b = Bankruptcy.objects.get()
        self.assertEqual((b.status, b.closed_at <= b.deadline_at + DAY), ("closed", True))

    def fund_firm(self, cents):
        self.assertTrue(company_services.fund_company(self.boss.pk, self.firm, cents).ok)
        return self.firm

    def test_what_is_left_after_every_debt_returns_to_the_former_owner(self):
        self.break_company(debt=1_000)
        lot = LiquidationLot.objects.get()
        owner = self.money(self.boss)
        self.assertTrue(self.offer(lot.pk, 100_000).ok)
        for day in range(32, 42):
            self.go(day)
        b = Bankruptcy.objects.get()
        self.assertEqual((b.losses, b.returned_to_owner, self.money(self.boss) - owner), (0, 94_000, 94_000))       # 100.000 − 5% − 1.000

    def test_who_may_not_buy_the_former_owner_players_and_companies_without_use_for_the_product(self):
        self.break_company()
        lot = LiquidationLot.objects.get().pk
        other = self.build                                                                            # outra empresa do antigo Dono (F4)
        self.assertRefused(self.offer(lot, 40_000, player=self.boss, company=other), "FORMER_OWNER_CANNOT_BUY")
        self.assertRefused(self.offer(lot, 40_000, player=self.boss, company=False), "FORMER_OWNER_CANNOT_BUY")
        self.assertRefused(self.offer(lot, 40_000, company=False), "BUYER_MUST_BE_COMPANY")
        shop = self.found(self.rich, "retail", "Loja", 0)
        company_services.fund_company(self.rich.pk, shop, 100_000)
        self.assertRefused(self.offer(lot, 40_000, company=shop), "NO_VALID_USE")
        self.assertTrue(self.offer(lot, 40_000).ok)
        self.assertRefused(self.offer(lot, 40_001), "ALREADY_TOP_BIDDER")
        with self.assertRaises(InsolvencyImmutableError):
            LiquidationBid.objects.get().save()

    def test_a_winner_who_cannot_pay_only_sends_the_asset_to_the_next_phase(self):
        self.break_company()
        lot = LiquidationLot.objects.get()
        self.assertTrue(self.offer(lot.pk, 40_000).ok)
        acc = self.account(self.buyer)
        self.assertTrue(ledger.transfer(acc, ledger.player_account(self.third.pk).pk, ledger.available_of(acc), Nature.SALE, key="spent", reference_kind="t",
                                        reference_id="1").ok)
        for day in range(32, 42):
            self.go(day)
        lot.refresh_from_db()
        self.assertEqual((lot.status, lot.tranche, lot.top_bid_cents, lot.bids, stock.quantity_of(self.firm, "wheat")), ("open", 1, None, 1, 40))

    def test_the_owner_waits_the_cooldown_to_found_again_and_other_companies_keep_working(self):
        self.break_company()
        self.assertRefused(company_services.found_company(self.boss.pk, "retail", "Nova", 0), "LIQUIDATION_PENDING")
        self.assertEqual(company_services.owner_of(self.build), self.boss.pk)
        for day in range(32, 62):
            self.go(day)
        closed = Bankruptcy.objects.get().closed_at
        res = company_services.found_company(self.boss.pk, "retail", "Nova", 0)
        self.assertRefused(res, "BANKRUPTCY_COOLDOWN", ends_at=closed + 30 * DAY)
        for day in range(62, 93):
            self.go(day)
        self.assertTrue(company_services.found_company(self.boss.pk, "retail", "Nova", 0).ok)

    def test_humans_and_bots_bid_through_the_shared_registry_and_the_history_is_public(self):
        self.break_company()
        lot = LiquidationLot.objects.get()
        target = {"lot": lot.pk, "bidder": self.company_ref(self.buyer), "amount_cents": 40_000}
        self.assertEqual(registry.execute_action(self.rich.pk, "bid_liquidation", {**target, "lot": 10 ** 9}).code, "LIQUIDATION_LOT_NOT_FOUND")
        self.assertTrue(registry.execute_action(self.rich.pk, "bid_liquidation", target).ok)
        self.assertEqual([r["phase"] for r in services.open_lots()], [1])
        view = services.bankruptcy_view(self.firm)
        self.assertEqual((view["former_owner"], view["status"], view["assets"][0]["product__key"]), (self.boss.pk, "liquidating", "wheat"))
