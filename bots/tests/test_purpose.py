"""Agir para alguma coisa (GD 2026-12-30, seção 7): sem repetição vazia, com opinião que dura e com o dinheiro público indo a quem precisa."""
import random
from decimal import Decimal
from unittest import mock

from bots import purpose, rewards, targets, tuning
from bots.constants import Goal, Personality
from budget.constants import Level
from budget.fiscal import account_of
from companies import services as companies
from companies.models import Company, Position
from companies.tests.base import CompanyTestCase
from django.test import SimpleTestCase
from inventory.models import InventoryItem, Shipment
from legislation import catalog as laws_catalog
from legislation.models import Suggestion
from ledger import services as ledger
from ledger.constants import Nature
from ledger.tests.base import fund_account


class DuesTests(CompanyTestCase):
    def test_who_can_spare_it_contributes_once_a_week(self):
        me, now = self.player.pk, self.clk.now()
        bank = ledger.get_or_create_account(ledger.AccountKind.MILITIA_BANK, 1)
        with mock.patch.object(purpose, "day_of_food", return_value=3_000):
            self.assertEqual(purpose.dues(me, 1, 29 * 3_000, now), [])                                         # menos de um mês de comida guardado
            self.assertEqual([t["amount_cents"] for t in purpose.dues(me, 1, 100_000, now)], [1_000, 3_000])
            fund_account(ledger.player_account(me), 10_000)
            self.assertTrue(ledger.transfer(ledger.player_account(me).pk, bank.pk, 1_000, Nature.DONATION, key="d1", reference_kind="militia", reference_id=1).ok)
            self.assertEqual(purpose.dues(me, 1, 100_000, now), [])
            self.assertTrue(purpose.dues(me, 1, 100_000, now + 7 * purpose.DAY))


class ResignTests(CompanyTestCase):
    def test_a_job_is_left_for_a_better_one(self):
        self.audit_companies_at_end = False
        who = self.new_player("empregada").pk
        self.assertTrue(purpose.wants(who, "resign"))                                                          # sem emprego, a máscara decide
        fund_account(ledger.player_account(self.player.pk), 10_000_000)
        firm = Company.objects.get(pk=companies.found_company(self.player.pk, "industrial", "Padaria", 0).detail["company"])
        Position.objects.create(company=firm, kind="worker", salary=1_000, status="filled", holder_id=who, created_at=0, hired_at=0)
        self.assertFalse(purpose.wants(who, "resign"))
        other = Position.objects.create(company=firm, kind="worker", salary=1_200, status="open", created_at=0)
        self.assertFalse(purpose.wants(who, "resign"))
        Position.objects.filter(pk=other.pk).update(salary=1_250)
        self.assertTrue(purpose.wants(who, "resign"))
        with tuning.override({"purpose": 0}):
            Position.objects.filter(pk=other.pk).delete()
            self.assertTrue(purpose.wants(who, "resign"))


class ConvictionTests(CompanyTestCase):
    def test_an_opinion_does_not_change_from_one_day_to_the_next(self):
        spec = laws_catalog.get("income_tax")
        first = [purpose.ideal(p, False, spec.key, spec.params[0]) for p in range(1, 60)]
        self.assertEqual(first, [purpose.ideal(p, False, spec.key, spec.params[0]) for p in range(1, 60)])
        self.assertGreater(len(set(first)), 3)                                                                 # e as pessoas discordam
        wage = laws_catalog.get("minimum_wage")
        for p in range(1, 20):                                                                                   # onde o bolso manda, patrão e empregado puxam para lados opostos
            self.assertLess(purpose.ideal(p, True, wage.key, wage.params[0]), purpose.ideal(p, False, wage.key, wage.params[0]))

    def test_steps_reach_the_ideal_and_stop(self):
        for law, start in (("income_tax", "5"), ("minimum_wage", "5000"), ("term_months_mayor", "4"), ("price_margin_category:food", "80")):
            spec = laws_catalog.get(law)
            param = spec.params[-1]
            for player in range(1, 15):
                value, steps = start, 0
                while (new := purpose.step_to_ideal(player, False, spec, param, value)) is not None:
                    self.assertTrue(Decimal(str(param.minimum)) <= Decimal(str(new)) <= Decimal(str(param.maximum)))
                    value, steps = new, steps + 1
                    self.assertLess(steps, 12, (law, player))

    def test_a_suggestion_on_the_table_is_not_repeated(self):
        spoken = purpose.agenda(self.player.pk, False, random.Random(1), self.clk.now(), most=99)
        self.assertTrue(spoken)
        law = spoken[0]["law"]
        s = Suggestion.objects.create(author_id=self.player.pk, law_key=law, kind="law", params=spoken[0]["params"], created_at=self.clk.now())
        again = lambda who: {t["law"] for t in purpose.agenda(who, False, random.Random(1), self.clk.now(), most=99)}                       # noqa: E731
        self.assertNotIn(law, again(self.player.pk))
        Suggestion.objects.filter(pk=s.pk).update(status="dismissed")
        self.assertNotIn(law, again(self.player.pk))                                                             # recusada ontem: não volta amanhã
        self.clk.advance(days=31)
        self.assertIn(law, again(self.player.pk))

    def test_who_wants_the_change_supports_it_and_the_others_do_not(self):
        yes = purpose.support(1, False, "minimum_wage", {"cents": 6_000})
        self.assertEqual((yes, purpose.support(1, False, "minimum_wage", {"cents": 4_000}), purpose.support(1, True, "minimum_wage", {"cents": 6_000})), (1, -1, -1))
        self.assertEqual(purpose.support(1, False, None, None), 0)


class GiftTests(CompanyTestCase):
    def test_only_what_is_left_over_goes_to_a_few_friends_once_a_week(self):
        for i in range(8):
            self.new_player(f"amigo{i}")
        me = self.player.pk
        self.assertEqual(purpose.gifts(me, "social", self.clk.now()), [])
        InventoryItem.objects.create(player_id=me, product=self.product("bread"), quantity=purpose.KEEP_FOOD)
        self.assertEqual(purpose.gifts(me, "social", self.clk.now()), [])                                         # é a comida dela
        InventoryItem.objects.filter(player_id=me).update(quantity=purpose.KEEP_FOOD + 3)
        found = {t["recipient"] for t in purpose.gifts(me, "social", self.clk.now())}
        self.assertLessEqual(len(found), purpose.FRIENDS["social"])
        self.assertEqual(found, set(purpose.friends(me, "social")))
        if found:
            Shipment.objects.create(sender_id=me, recipient_id=min(found), product=self.product("bread"), quantity=1, sequence=1, reference_value=1, fee=0, at=self.clk.now())
            self.assertNotIn(min(found), {t["recipient"] for t in purpose.gifts(me, "social", self.clk.now())})

    def product(self, key):
        from catalog.models import Product
        return Product.objects.get(key=key)


class TransferTests(CompanyTestCase):
    def spend(self, account, cents, key):
        res = ledger.transfer(account.pk, ledger.player_account(self.player.pk).pk, cents, Nature.DONATION, key=key, reference_kind="test", reference_id=key)
        self.assertTrue(res.ok, res)

    def test_the_union_covers_what_is_missing_and_nothing_else(self):
        from geography.models import State
        state = State.objects.order_by("pk").first()
        union, below = account_of(Level.UNION, 0), account_of(Level.STATE, state.pk)
        fund_account(union, 100_000_000)
        fund_account(below, 3_000_000)
        ask = lambda: purpose.transfers(Level.UNION, 0, Level.STATE, [state.pk])                                 # noqa: E731
        self.assertEqual(ask(), [])                                                                               # ninguém gastou, ninguém precisa
        self.spend(below, 2_800_000, "obra")
        self.clk.advance(days=1)
        daily = purpose.daily_spending(Level.STATE, state.pk)
        self.assertEqual(daily, 200_000)
        self.assertEqual(ask()[0]["amount"], daily * purpose.NEIGHBOUR_DAYS - 200_000)
        self.spend(union, 99_000_000, "gasto da União")                                                          # agora a própria União está no aperto
        self.clk.advance(days=1)
        self.assertEqual(ask(), [])


class WornTests(SimpleTestCase):
    def test_repeating_an_empty_act_pays_less_and_less(self):
        before = {"at": 0, "health": 100, "nutrition": 100}
        pay = lambda n: rewards.components(before, "name_substitute", True, before, {"actions": {"name_substitute": {"n": n}}, "last_action": "work"})["politics"]                       # noqa: E731
        self.assertGreater(pay(0), 5 * pay(200))
        with tuning.override({"purpose": 0}):
            self.assertEqual(pay(0), pay(200))

    def test_curiosity_belongs_to_the_curious(self):
        self.assertTrue(purpose.curious(Personality.EXPLORER.value, Goal.WEALTH.value))
        self.assertTrue(purpose.curious(Personality.CASUAL.value, Goal.DISCOVERY.value))
        self.assertFalse(purpose.curious(Personality.OPTIMIZER.value, Goal.WEALTH.value))


class TripTests(CompanyTestCase):
    def test_without_a_reason_nobody_pays_for_a_ticket(self):
        view = lambda personality: targets.View(self.player.pk, random.Random(1), self.clk.now(), personality, Goal.WEALTH.value)                                                      # noqa: E731
        fund_account(ledger.player_account(self.player.pk), 100_000_000)
        self.assertEqual(targets.ENUMERATORS["travel"](view(Personality.OPTIMIZER.value)), [])
        with tuning.override({"purpose": 0}):
            self.assertTrue(targets.ENUMERATORS["travel"](view(Personality.OPTIMIZER.value)))


class SlowSpendingTests(SimpleTestCase):
    def test_a_course_and_a_lot_are_bought_with_a_share_of_what_is_left(self):
        self.assertTrue(purpose.afford_course(Goal.EDUCATION.value, 1_000, 500))
        self.assertFalse(purpose.afford_course(Goal.WEALTH.value, 1_000, 500))
        courses = ["law", "medicine", "economics"]
        self.assertEqual({purpose.favourite_course(7, courses) for _ in range(5)}, {purpose.favourite_course(7, courses)})
        self.assertGreater(len({purpose.favourite_course(p, courses) for p in range(30)}), 1)
        self.assertEqual((purpose.land_budget(Goal.PROPERTIES.value, 1_000, 5), purpose.land_budget(Goal.WEALTH.value, 1_000, 0), purpose.land_budget(Goal.WEALTH.value, 1_000, 2)), (600, 250, 0))


class NeedTests(SimpleTestCase):
    def test_who_has_little_put_aside_goes_to_work_first(self):
        push = lambda days, **o: tuning.instinct({"employed": True, "food_days": days, **o}, "work")                                           # noqa: E731
        self.assertGreater(push(0), push(15))
        self.assertGreater(push(15), push(30))
        self.assertEqual(push(30), push(90))
        self.assertEqual(tuning.instinct({"employed": False, "food_days": 0}, "work"), 0)
        with tuning.override({"purpose": 0}):
            self.assertEqual(push(0), push(90))


class LandTests(CompanyTestCase):
    def test_a_lot_is_bought_for_what_it_is_worth_not_for_what_the_next_buyer_may_pay(self):
        from geography.models import Lot
        from properties.models import Listing, LotTitle
        lot, seller = Lot.objects.order_by("pk").first(), self.new_player("dono do lote")
        LotTitle.objects.create(lot=lot, owner_kind="player", owner_id=seller.pk, since=0) if not LotTitle.objects.filter(lot=lot).exists() else LotTitle.objects.filter(lot=lot).update(owner_kind="player", owner_id=seller.pk)
        fund_account(ledger.player_account(self.player.pk), 100_000_000)
        worth = purpose.fair_price(lot.pk, self.clk.now())
        view = lambda who, goal: targets.View(who.pk, random.Random(1), self.clk.now(), None, goal)                                              # noqa: E731
        listing = Listing.objects.create(lot=lot, seller_kind="player", seller_id=seller.pk, price_cents=worth, listed_at=0)
        self.assertEqual(len(targets.ENUMERATORS["buy_property"](view(self.player, Goal.PROPERTIES.value))), 1)
        Listing.objects.filter(pk=listing.pk).update(price_cents=worth * 2)
        self.assertEqual(targets.ENUMERATORS["buy_property"](view(self.player, Goal.PROPERTIES.value)), [])

    def test_a_bid_that_is_winning_counts_as_land(self):
        with mock.patch.object(purpose.Auction.objects, "filter") as winning:
            winning.return_value.count.return_value = 2
            self.assertEqual(purpose.lots_of(1), 2)
            self.assertEqual(purpose.land_budget(Goal.WEALTH.value, 1_000, purpose.lots_of(1)), 0)
            self.assertEqual(winning.call_args.kwargs, {"status": "open", "top_bidder_kind": "player", "top_bidder_id": 1})
