"""Onde há lugar para uma empresa nova: a conta usa só o que o Mercado mostra a todos."""
import random
from decimal import Decimal
from unittest import mock

from bots import targets, tuning, ventures
from market.models import Offer
from market.tests.test_offers import OfferBase


class VenturesTests(OfferBase):
    def world(self, *, between=None, stores=None, offered=None, shelves=None, short=()):
        """Unidades negociadas e anunciadas, entre empresas e nas lojas."""
        for name, rows in (("_traded", {False: between or {}, True: stores or {}}), ("_offered", {False: offered or {}, True: shelves or {}})):
            patch = mock.patch.object(ventures, name, side_effect=lambda flag, rows=rows: rows[flag])
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch("bots.business.in_short_supply", return_value=frozenset(short))
        patch.start()
        self.addCleanup(patch.stop)

    def test_there_is_room_while_what_is_on_sale_does_not_pile_up(self):
        self.world(between={"flour": 70, "wheat": 70}, offered={"flour": 50, "wheat": 51}, short=("rice",))
        self.assertTrue(ventures.room("flour"))                                    # cinco dias de vendas
        self.assertFalse(ventures.room("wheat"))
        self.assertTrue(ventures.room("rice"))                                     # ninguém vende e faz falta
        self.assertFalse(ventures.room("bread"))                                   # ninguém compra
        self.assertFalse(ventures.room("rice", stores=True))

    def test_a_work_is_worth_the_price_less_tax_inputs_and_wage(self):
        with mock.patch.object(ventures.pricing, "reference_of", side_effect=lambda p: Decimal(1_000 if p.key == "flour" else 300)), \
                mock.patch.object(ventures.legal, "sales_tax_rate", return_value=Decimal("0.1")), mock.patch.object(ventures.firm, "first_wage", return_value=500):
            recipe = ventures.catalog.recipe_of("flour")
            made = ventures.production.output_per_work("flour", Decimal(1), Decimal(0)).value
            material = sum(300 * i.quantity for i in recipe.inputs) / recipe.yield_quantity
            self.assertEqual(ventures.worth("flour"), made * (900 - material) - 500)
        with mock.patch.object(ventures.pricing, "reference_of", return_value=None):
            self.assertIsNone(ventures.worth("flour"))                              # sem referência não há conta: não é zero

    def test_a_store_needs_a_gap_between_the_shelf_and_the_supplier(self):
        self.audit_companies_at_end = False
        mill = self.new_company(self.owner(self.shop), "industrial", "Padaria")
        rows = lambda price: [Offer.objects.create(company_id=c, product=ventures.catalog.get_product("bread"), unit_price_cents=p, quantity=5, remaining=5, status="open", created_by=1, created_at=0) for c, p in ((mill, 1_000), (self.shop, price))]      # noqa: E731
        self.assertIsNone(ventures.store_worth("bread"))
        rows(1_050)
        self.assertLess(ventures.store_worth("bread"), 0)
        Offer.objects.all().delete()
        rows(1_500)
        self.assertGreater(ventures.store_worth("bread"), 0)
        Offer.objects.all().delete()                                               # anúncios criados à mão, sem estoque: fora da auditoria do fim do teste

    def test_a_slice_of_the_customers_must_pay_someone(self):
        self.world(stores={"bread": 850}, between={"bread": 850})
        with mock.patch.object(ventures.firm, "first_wage", return_value=500):
            gain = Decimal(10 * 260 - 500)                                         # R$ 2,60 por pão, dez pães por Trabalhar
            for stores, fits in ((0, True), (2, True), (3, False), (8, False)):
                with mock.patch.object(ventures, "_sellers", return_value={"bread": stores}):
                    self.assertIs(ventures.fits_one_more("bread", True, gain, Decimal(10)), fits, stores)
            with mock.patch.object(ventures, "_sellers", return_value={"bread": 2}):
                self.assertFalse(ventures.fits_one_more("bread", True, Decimal(-200), Decimal(10)))
            self.assertTrue(ventures.fits_one_more("rice", True, gain, Decimal(10)))

    def options(self, seed=3):
        view = targets.View(self.owner(self.shop).pk, random.Random(seed), self.clk.now())
        view = mock.Mock(companies=[], spare=10 ** 9, rng=view.rng, player_id=view.player_id, day=view.day)
        return {t["type"] for t in targets.ENUMERATORS["found_company"](view)}

    def test_who_founds_a_company_looks_for_the_gap(self):
        with mock.patch.object(ventures, "chances", return_value={"matrix": {}, "industrial": {"flour": Decimal(600)}, "retail": {}}):
            self.assertEqual(self.options(), {"industrial"})
            with mock.patch.object(ventures, "EXPLORE", 1):
                self.assertGreater(len(self.options()), 1)                          # o curioso ainda abre outra coisa
            with tuning.override({"management": 0}):
                self.assertGreater(len(self.options()), 1)
        with mock.patch.object(ventures, "chances", return_value={"matrix": {}, "industrial": {}, "retail": {}}):
            self.assertEqual(self.options(), set())                                 # sem lugar em ramo nenhum, guarda o dinheiro

    def test_the_line_is_chosen_among_the_best_paid(self):
        with mock.patch.object(ventures, "chances", return_value={"industrial": {"flour": Decimal(600), "bread": Decimal(200), "pasta": Decimal(400), "steel": Decimal(900)}}):
            self.assertEqual(ventures.products("industrial", ["flour", "bread", "pasta"]), ["flour", "pasta"])
            self.assertEqual(ventures.products("matrix", ["wheat"]), [])
