"""
Mercado integrado com o resto do jogo (D-02): vendedor que trabalha de verdade, falência durante a negociação, empresas do mesmo Dono e uso industrial do que está
reservado. Aqui nada da capacidade de venda é simulado: ela nasce do Trabalhar do Vendedor.
"""
from unittest import mock

from companies import production, retail, services as companies, stock
from companies.audit import audit_companies
from companies.models import Company
from companies.tests.stocking import put_stock
from companies.tests.test_retail import RetailBase
from insolvency.audit import audit_insolvency
from insolvency.tests.test_insolvency import InsolvencyBase
from inventory import services as inventory
from inventory.audit import audit_inventory
from ledger import services as ledger
from ledger.audit import ledger_metrics
from market import offers
from market.audit import audit_market
from market.models import MarketTransaction, Offer
from players import registry


def do(player, action, **target):
    return registry.execute_action(player.pk, action, target)


class SellerFlowTests(RetailBase):
    def setUp(self):
        super().setUp()
        self.buyer = self.new_player("comprador")
        self.fund(self.buyer, 10_000)
        self.me = {"kind": "player", "id": self.buyer.pk}
        self.offer = do(self.boss, "create_offer", company=self.shop, product="bread", quantity=100, unit_price_cents=700).detail["offer"]

    def buy(self, quantity):
        return do(self.buyer, "buy_offer", offer=self.offer, quantity=quantity, buyer=self.me)

    def test_the_shop_sells_only_what_its_salesperson_worked_for(self):
        self.assertEqual(self.buy(1).code, "SALES_CAPACITY_EXCEEDED")                 # anunciado, com estoque, mas ninguém trabalhou hoje
        self.work(self.seller)
        room = retail.capacity_status(self.shop, self.clk.now())["available"]
        self.assertGreater(room, 0)
        circulating = ledger_metrics()["in_circulation"]
        self.assertEqual(self.buy(room + 1).code, "SALES_CAPACITY_EXCEEDED")
        self.assertTrue(self.buy(room).ok)
        self.assertEqual(self.buy(1).code, "SALES_CAPACITY_EXCEEDED")
        self.assertEqual((inventory.quantity_of(self.buyer.pk, "bread"), stock.quantity_of(self.shop, "bread")), (room, 300 - room))     # nada nasce nem some
        self.assertEqual(ledger_metrics()["in_circulation"], circulating)
        self.work(self.seller)
        self.assertTrue(self.buy(1).ok)
        for report in (audit_market(), audit_inventory(), audit_companies()):
            self.assertTrue(report.ok, report.findings)

    def test_the_seller_receives_the_net_and_the_union_the_tax_of_the_law(self):
        self.work(self.seller)
        shop, union = companies.company_account(self.shop).pk, ledger.union_account().pk
        before = ledger.balance_of(shop), ledger.balance_of(union)
        res = self.buy(3)
        self.assertTrue(res.ok, res)
        from companies import legal
        tax = int(2_100 * legal.sales_tax_rate())
        self.assertEqual((ledger.balance_of(shop) - before[0], ledger.balance_of(union) - before[1]), (2_100 - tax, tax))


class RelatedCompaniesTests(RetailBase):
    def test_two_companies_of_the_same_owner_trade_like_any_other_pair(self):
        """Partes relacionadas: permitido, registrado com as duas pontas, ao preço anunciado e com o mesmo imposto (nenhum atalho entre caixas)."""
        farm = self.found(self.boss, "matrix", "Fazenda do Chefe", 0)
        self.fund(self.boss, 5_000)
        self.assertTrue(companies.fund_company(self.boss.pk, self.firm, 100_000).ok)
        put_stock(farm, "wheat", 50, "w")
        offer = do(self.boss, "create_offer", company=farm, product="wheat", quantity=50, unit_price_cents=100).detail["offer"]
        self.assertEqual(do(self.boss, "buy_offer", offer=offer, quantity=1, buyer={"kind": "company", "id": farm}).code, "SAME_PARTY")
        res = do(self.boss, "buy_offer", offer=offer, quantity=20, buyer={"kind": "company", "id": self.firm})
        self.assertTrue(res.ok, res)
        self.assertGreater(res.detail["tax_cents"], 0)
        tx = MarketTransaction.objects.get()
        self.assertEqual((tx.seller_id, tx.buyer_id), (farm, self.firm))


class IndustrialReservationTests(RetailBase):
    def test_reserved_stock_is_not_an_input_of_the_company_that_announced_it(self):
        before = stock.quantity_of(self.firm, "wheat")
        self.assertTrue(stock.credit_stock(self.firm, "wheat", 10, origin="t", key="w", reference_kind="t", reference_id="1").ok)
        with mock.patch.object(offers.catalog, "has_channel", return_value=True):
            self.assertTrue(do(self.boss, "create_offer", company=self.firm, product="wheat", quantity=10, unit_price_cents=100).ok)
        wheat = production._needs("flour")[0]
        self.assertEqual(production._inputs_stock(self.firm, wheat)["wheat"], before)
        self.assertTrue(do(self.boss, "cancel_offer", offer=Offer.objects.get().pk).ok)
        self.assertEqual(production._inputs_stock(self.firm, wheat)["wheat"], before + 10)


class BankruptcyDuringTradeTests(InsolvencyBase):
    def test_the_decree_releases_the_offers_and_the_stock_goes_to_liquidation(self):
        self.audit_properties_at_end = False
        offer = do(self.boss, "create_offer", company=self.firm, product="wheat", quantity=30, unit_price_cents=100)
        self.assertTrue(offer.ok, offer)
        self.break_company()
        row = Offer.objects.get()
        self.assertEqual((row.status, row.remaining), ("released", 30))
        late = do(self.rich, "buy_offer", offer=row.pk, quantity=1, buyer={"kind": "company", "id": self.buyer})
        self.assertEqual(late.code, "OFFER_NOT_OPEN")
        self.assertEqual(stock.reserved_of(self.firm, row.product_id), 0)                 # o lote de liquidação leva o estoque inteiro
        self.assertEqual(Company.objects.get(pk=self.firm).status, "liquidating")
        for report in (audit_market(), audit_insolvency()):
            self.assertTrue(report.ok, report.findings)

    def test_an_insolvent_company_can_still_sell_its_stock_to_recover(self):
        """D-17: o que a insolvência suspende é capacidade NOVA de venda; vender o que já existe é o caminho de recuperação (25 §25.3)."""
        offer = do(self.boss, "create_offer", company=self.firm, product="wheat", quantity=30, unit_price_cents=100).detail["offer"]
        self.debt_day = 1
        self.go_day(1)
        self.owe(3_000)
        for day in range(1, 6):
            self.go(day)
        from companies.finance import state_of
        self.assertEqual(state_of(self.firm).value, "insolvent")
        res = do(self.rich, "buy_offer", offer=offer, quantity=30, buyer={"kind": "company", "id": self.buyer})
        self.assertTrue(res.ok, res)
        self.assertEqual(ledger.balance_of(self.account()) , 3_000 - res.detail["tax_cents"])
