"""Cesta alimentar inicial (D-20): três dias, uma vez, só para comer."""
from decimal import Decimal

from django.db import IntegrityError, transaction

from catalog.loader import sync_catalog
from core import clock
from inventory import auto, basket, services
from inventory.audit import audit_inventory
from inventory.models import BasketMovement, FoodBasket, InventoryImmutableError, InventoryItem
from inventory.params import BASKET_DAYS, BASKET_PRODUCT
from players import registry
from players.models import Player
from players.services import sync_player

from ledger.tests.base import LedgerHelpers
from players.tests.base import PlayerTestCase


def inventory_exists(player):
    return InventoryItem.objects.filter(player=player).exists()


class BasketTests(LedgerHelpers, PlayerTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        sync_catalog()

    def setUp(self):
        super().setUp()
        self.ledger_setup()
        self.alice, self.bob = self.new_player("cesta_a"), self.new_player("cesta_b")

    def _hungry(self, player, nutrition="5"):
        Player.objects.filter(pk=player.pk).update(nutrition=Decimal(nutrition), processed_until=clock.now())

    def test_the_size_comes_from_the_nutrition_rules(self):
        size = basket.units_for(BASKET_PRODUCT, BASKET_DAYS)
        need = basket.daily_nutrition_need()
        self.assertEqual(need.value, Decimal("72"))                      # 0,5 por ciclo de 10 min
        self.assertEqual(size.value, 8)                                   # 216 de Nutrição ÷ 30 por unidade, arredondado para cima
        box = FoodBasket.objects.get(player=self.alice)
        self.assertEqual((box.granted, box.remaining), (8, 8))
        self.assertGreaterEqual(box.granted * 30, need.value * BASKET_DAYS)

    def test_granted_once_even_if_asked_again(self):
        self.assertIsNone(basket.grant(self.alice, clock.now()))
        with self.assertRaises(IntegrityError), transaction.atomic():
            FoodBasket.objects.create(player=self.alice, product=FoodBasket.objects.first().product, granted=1, remaining=1, granted_at=0)
        box = FoodBasket.objects.get(player=self.alice)
        with self.assertRaises(InventoryImmutableError):
            box.delete()
        with self.assertRaises(InventoryImmutableError):
            BasketMovement.objects.filter(basket=box).delete()

    def test_it_can_be_eaten_but_never_moved(self):
        self._hungry(self.alice)
        self.assertEqual(services.quantity_of(self.alice.pk, "bread"), 0)
        self.assertFalse(services.send_item(self.alice.pk, self.bob.pk, "bread", 1).ok)
        self.assertFalse(inventory_exists(self.bob))
        from inventory.constants import Operation
        sold = services.debit(self.alice.pk, "bread", 1, operation=Operation.SALE, destination="x", key="k", reference_kind="t", reference_id="1")
        self.assertFalse(sold.ok)
        res = registry.execute_action(self.alice.pk, "consume", "bread")
        self.assertTrue(res.ok, res)
        self.assertEqual((res.detail["source"], basket.remaining(self.alice.pk)), ("basket", 7))
        self.assertEqual(res.detail["nutrition"], Decimal(35))
        self.assertTrue(audit_inventory().ok)

    def test_auto_consumption_uses_it(self):
        auto.configure(self.alice.pk, True)
        self._hungry(self.alice, "9")
        sync_player(self.alice.pk)
        self.assertEqual(basket.remaining(self.alice.pk), 7)
        self.assertTrue(BasketMovement.objects.filter(basket__player=self.alice, automatic=True, delta=-1).exists())
        self.assertTrue(audit_inventory().ok)

    def test_it_runs_out_and_the_refusal_is_the_usual_one(self):
        for _ in range(8):
            self._hungry(self.alice)
            self.assertTrue(services.consume(self.alice.pk, "bread").ok)
        self.assertEqual(services.consume(self.alice.pk, "bread").code, "NOT_IN_INVENTORY")
        self.assertIsNone(basket.food_in(self.alice.pk))

    def test_three_days_of_eating_only_the_basket_never_reach_zero_nutrition(self):
        auto.configure(self.alice.pk, True)
        for _ in range(BASKET_DAYS * 24 * 6):
            self.clk.advance(seconds=600)
            self.assertGreater(sync_player(self.alice.pk).nutrition, 0)

    def test_the_audit_notices_a_basket_that_does_not_add_up(self):
        FoodBasket.objects.filter(player=self.alice).update(remaining=3)
        self.assertIn("BASKET_MISMATCH", str(audit_inventory().findings))
