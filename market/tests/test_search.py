"""Pesquisa do Mercado (D-02): filtros antes do limite, iguais para humanos e Bots."""
import random
from unittest import mock

from bots.targets import ENUMERATORS, View
from catalog import services as catalog
from catalog.models import Product
from core.readscope import read_scope, steady_scope
from companies import retail
from companies.models import Company
from market import search
from market.models import Offer
from market.search import Query, SearchError

from .test_offers import OfferBase


class SearchTests(OfferBase):
    def put(self, company, product, price, qty=10, at=None):
        """Oferta direto na tabela: aqui se testa a PESQUISA, não o anúncio."""
        return Offer.objects.create(company_id=company, product=Product.objects.get(key=product), unit_price_cents=price, quantity=qty, remaining=qty, created_by=1,
                                    created_at=self.clk.now() if at is None else at).pk

    def tearDown(self):
        Offer.objects.all().delete()                       # não há estoque por trás: a auditoria do Mercado não se aplica a estas linhas
        super().tearDown()

    def ids(self, **kw):
        return [o["offer"] for o in search.search(Query(**kw))["offers"]]

    def test_food_is_found_behind_thousands_of_irrelevant_offers(self):
        pen = Product.objects.get(key="pen")
        Offer.objects.bulk_create([Offer(company_id=self.shop, product=pen, unit_price_cents=1, quantity=1, remaining=1, created_by=1, created_at=self.clk.now()) for _ in range(5_000)])
        bread = self.put(self.shop, "bread", 900)
        self.assertEqual(self.ids(purpose="food"), [bread])
        self.assertEqual(search.search(Query(audience="player"))["total"], 5_001)
        view = View(self.worker.pk, random.Random(1), self.clk.now())
        with mock.patch.object(retail, "selling_now", return_value={self.shop: 10}), catalog.static_catalog(), steady_scope(), read_scope(), self.assertNumQueries(16):                    # custo fixo (5 são da reserva para comida): não cresce com o número de ofertas
            targets = ENUMERATORS["buy_offer"](view)
        self.assertIn(bread, {t["offer"] for t in targets})             # o Bot com fome acha o pão

    def test_a_shop_without_a_seller_today_has_the_product_and_does_not_sell(self):
        other = self.new_company(self.third, "retail", "Mercadinho")
        cheap, dear = self.put(self.shop, "bread", 700), self.put(other, "bread", 900)
        with mock.patch.object(retail, "selling_now", return_value={other: 3}):
            self.assertEqual(self.ids(product="bread"), [cheap, dear])
            self.assertEqual(self.ids(product="bread", sells_now=True), [dear])
            self.assertEqual([o["sells_now"] for o in search.search(Query(product="bread"))["offers"]], [0, 3])
            self.assertEqual(search.cheapest_per_product(Query(purpose="food", audience="player", sells_now=True))[0]["offer"], dear)

    def test_every_filter(self):
        farm = self.new_company(self.third, "matrix", "Fazenda")
        bread, pen, wheat, wood = self.put(self.shop, "bread", 900, 5), self.put(self.shop, "pen", 200, 50), self.put(farm, "wheat", 100, 500), self.put(farm, "wood", 300, 40)
        for query, expected in (({"purpose": "food"}, [bread]), ({"purpose": "consumer_goods"}, [pen]), ({"purpose": "raw_material"}, [wheat, wood]), ({"purpose": "equipment"}, [pen]),
                                ({"category": "material"}, [wheat, wood]), ({"subcategory": "extractive"}, [wood]), ({"product": "wheat"}, [wheat]), ({"audience": "company"}, [wheat, wood]),
                                ({"audience": "player"}, [pen, bread]), ({"min_price": 200, "max_price": 300}, [pen, wood]), ({"min_quantity": 50}, [wheat, pen]), ({"text": "pao"}, [bread]),
                                ({"text": "PÃO"}, [bread]), ({"text": "xyz"}, []), ({"exclude_companies": (farm,)}, [pen, bread]), ({"products": frozenset({"wheat", "pen"})}, [wheat, pen]),
                                ({"purpose": "industrial_input", "max_price": 100}, [wheat])):
            self.assertEqual(self.ids(**query), expected, query)
        self.assertIn(wood, self.ids(purpose="industrial_input"))

    def test_sorting_and_paging_are_stable_and_complete(self):
        a, b, c = self.put(self.shop, "bread", 5, 1, at=10), self.put(self.shop, "bread", 5, 9, at=30), self.put(self.shop, "bread", 4, 5, at=20)
        self.assertEqual([self.ids(sort=s) for s in ("price", "-price", "quantity", "-quantity", "oldest", "newest")],
                         [[c, a, b], [a, b, c], [a, c, b], [b, c, a], [a, c, b], [b, c, a]])
        pages = [search.search(Query(page=n, page_size=2)) for n in (1, 2, 3)]
        self.assertEqual([[o["offer"] for o in p["offers"]] for p in pages], [[c, a], [b], []])
        self.assertEqual({(p["total"], p["pages"]) for p in pages}, {(3, 2)})

    def test_location_filter_uses_where_the_company_operates(self):
        from geography.models import Lot
        from properties.models import CompanyLocation
        here = self.put(self.shop, "bread", 5)
        lot = Lot.objects.select_related("neighborhood__city").first()
        CompanyLocation.objects.filter(company_id=self.shop).delete()
        self.assertEqual(self.ids(city=lot.neighborhood.city_id), [])
        placed = CompanyLocation.objects.create(company_id=self.shop, lot=lot, since=self.clk.now())
        try:
            for q in ({"city": lot.neighborhood.city_id}, {"state": lot.neighborhood.city.state_id}, {"neighborhood": lot.neighborhood_id}):
                self.assertEqual(self.ids(**q), [here])
            self.assertEqual(self.ids(city=lot.neighborhood.city_id + 999), [])
        finally:
            placed.delete()

    def test_closed_offers_and_closed_companies_do_not_appear(self):
        pk = self.put(self.shop, "bread", 5)
        Offer.objects.filter(pk=pk).update(status="cancelled", closed_at=self.clk.now())
        self.assertEqual(self.ids(), [])
        self.put(self.shop, "bread", 5)
        Company.objects.filter(pk=self.shop).update(status="liquidating")
        self.assertEqual(self.ids(), [])
        Company.objects.filter(pk=self.shop).update(status="operating")

    def test_an_invalid_filter_is_refused_not_ignored(self):
        for bad in ({"purpose": "x"}, {"category": "x"}, {"sort": "x"}, {"min_price": -1}, {"max_price": "5"}, {"page": 0}, {"page_size": 101}, {"product": "nope"}, {"audience": "x"}):
            with self.assertRaises(SearchError, msg=bad):
                search.search(Query(**bad))

    def test_the_cheapest_of_each_product_compares_all_offers(self):
        for i in range(150):
            self.put(self.shop, "pen", 100 + i)
        best = self.put(self.shop, "bread", 700)
        self.put(self.shop, "bread", 701)
        self.assertEqual([(r["product"], r["unit_price_cents"]) for r in search.cheapest_per_product(Query(audience="player"))], [("pen", 100), ("bread", 700)])
        self.assertEqual(search.cheapest_per_product(Query(purpose="food"))[0]["offer"], best)

    def test_the_construction_purpose_comes_from_the_catalog_recipe(self):
        farm = self.new_company(self.third, "matrix", "Pedreira")
        stone, wheat = self.put(farm, "stone", 5), self.put(farm, "wheat", 5)
        found = self.ids(purpose="construction")
        from catalog.services import recipe_of
        self.assertEqual(stone in found, "stone" in {i.key for i in recipe_of("construction_materials").inputs})
        self.assertNotIn(wheat, found)
