"""Ações, mobilização, combate, treinamento, produção e requisições (design/19 §19.8-19.39; números de `19a`)."""
from decimal import Decimal
from unittest import mock

from companies import legal, stock
from companies.tests.stocking import put_stock
from core import ticks
from core.models import WorldClock
from geography.services import national_capital
from hospital.models import HospitalStay
from ledger import services as ledger
from ledger.constants import Nature
from ledger.models import Entry
from ledger.tests.base import fund_account
from military import formulas, operations, params, services as s, supply
from military.constants import OperationStatus, Rank
from military.models import ArmyState, Militia, Operation, OperationDay, Participant, Requisition, Soldier
from players.models import Player
from politics import rules as politics, services as politics_services
from politics.constants import Office
from procurement import services as public_stock
from procurement.constants import PublicStockOperation
from skills.models import PlayerSkill, Specialization
from travel.models import Journey, PlayerLocation

from .test_military import MilitaryBase

D = Decimal
DAY = 86_400


class OperationsBase(MilitaryBase):
    members = 6

    def setUp(self):
        super().setUp()
        ledger.clear_tax_resolvers()                                                     # outros testes limpam os resolvedores: aqui o real vale
        ledger.register_tax_resolver(operations.RESOLVER, operations.tax_resolver)
        WorldClock.load()
        WorldClock.objects.update(world_processed_until=self.clk.now())
        self.people = [self.person(f"m{i}") for i in range(self.members)]
        self.leader = self.people[0]
        self.militia = s.seed_militia(self.leader.pk, "Os Livres", scenario="teste", members=[p.pk for p in self.people[1:]]).detail["militia"]
        self.bank = s.bank_of(self.militia)
        fund_account(self.bank, 5_000_000)
        self.town = national_capital()
        PlayerSkill.objects.filter(player__in=self.people, skill="physical").update(level=40)

    def stockpile(self, account, **products):
        for key, n in products.items():
            self.assertTrue(public_stock.move_stock(account.pk, key, n, PublicStockOperation.SCENARIO, key=f"teste:{account.pk}:{key}:{self.clk.now()}", reference_kind="scenario", reference_id="t").ok)

    def arm(self, n=20):
        self.stockpile(self.bank, improvised_weapons=n, improvised_armor=n, militia_medical_kit=n)

    def arm_army(self, n=20):
        self.stockpile(ledger.union_account(), military_weapons=n, military_armor=n, military_medical_kits=n)

    def army(self, n, physical=100, city=None, rank=Rank.CAPTAIN):
        soldiers = [self.person(f"sold{i}") for i in range(n)]
        from geography.models import City
        self.base_in(city or City.objects.get(pk=self.town), soldiers=soldiers)
        Soldier.objects.filter(player__in=soldiers).update(enlisted_at=self.clk.now() - 40 * DAY)
        PlayerSkill.objects.filter(player__in=soldiers, skill="physical").update(level=physical)
        self.officer = soldiers[0]
        self.promote(self.officer, rank)
        return soldiers

    def promote(self, player, rank):
        from military.models import RankChange
        row = s.soldier_of(player.pk)
        RankChange.objects.create(soldier=row, old=row.rank, new=rank.value, by=self.president.pk, at=self.clk.now())
        Soldier.objects.filter(pk=row.pk).update(rank=rank.value)

    def declare(self, kind="violent", seat=False, city=None):
        res = self.do(self.leader, "declare_operation", {"city": city or self.town, "kind": kind, "seat": seat})
        self.assertTrue(res.ok, res)
        return Operation.objects.get(pk=res.detail["operation"])

    def join(self, op, people=None):
        for p in people or self.people:
            self.healthy(p)
            res = self.do(p, "join_operation", {"operation": op.pk})
            self.assertTrue(res.ok, res)

    def healthy(self, *people):
        Player.objects.filter(pk__in=[p.pk for p in people]).update(nutrition=100, health=100, energy=100, burnout=0, burnout_active=False, health_critical=False)

    def turn(self, n=1):
        for _ in range(n):
            everyone = list(Player.objects.all())
            self.healthy(*everyone)
            self.clk.advance(days=1)
            ticks.advance_world()


class DeclarationTests(OperationsBase):
    def test_the_goal_and_the_deadline_are_frozen_from_the_revenue_of_the_city(self):
        self.assertEqual([formulas.duration_days(r) for r in (0, 1_000_000, 100_000_000, 10 ** 12)], [3, 4, 7, 10])
        op = self.declare()
        self.assertEqual((op.days, op.target, op.status), (3, D(150), "active"))
        self.assertEqual(self.do(self.leader, "declare_operation", {"city": self.town, "kind": "violent", "seat": False}).code, "ALREADY_IN_OPERATION")
        self.assertEqual(self.do(self.people[1], "declare_operation", {"city": self.town, "kind": "violent", "seat": False}).code, "NOT_LEADER")

    def test_only_the_national_capital_has_the_seat_and_a_city_holds_one_action(self):
        from geography.models import City
        other = City.objects.exclude(pk=self.town).first()
        self.assertEqual(self.do(self.leader, "declare_operation", {"city": other.pk, "kind": "peaceful", "seat": True}).code, "NOT_THE_CAPITAL")
        self.declare(seat=True)
        rival = self.person("rival")
        s.seed_militia(rival.pk, "Rivais", scenario="teste")
        self.assertEqual(self.do(rival, "declare_operation", {"city": self.town, "kind": "peaceful", "seat": False}).code, "CITY_UNDER_OPERATION")
        self.assertEqual(Operation.objects.get().target, D(225))                               # 19.35: alvo × 1,5

    def test_participants_neither_work_nor_study_and_leaving_the_militia_ends_the_participation(self):
        op, p = self.declare(), self.people[1]
        self.join(op, [p])
        for action in ("work", "study"):
            self.assertIn("IN_OPERATION", self.do(p, action).detail["reasons"])
        self.assertEqual(self.do(p, "join_operation", {"operation": op.pk}).code, "ALREADY_IN_OPERATION")
        self.assertEqual(self.do(self.officerless(), "join_operation", {"operation": op.pk}).code, "NOT_A_MEMBER")
        self.assertTrue(self.do(p, "leave_militia").ok)
        self.assertEqual(Participant.objects.get(player=p).status, "left")
        self.assertNotIn("IN_OPERATION", self.do(p, "study").detail.get("reasons", []))

    def officerless(self):
        return self.person("ninguem")

    def test_nobody_shows_up_and_the_action_is_abandoned(self):
        op = self.declare()
        self.turn()
        op.refresh_from_db()
        self.assertEqual(op.status, "abandoned")
        self.assertEqual(self.do(self.leader, "declare_operation", {"city": self.town, "kind": "peaceful", "seat": False}).code, "MILITIA_RESTING")
        self.turn(7)
        self.declare("peaceful")


class CombatTests(OperationsBase):
    def test_uncontested_armed_people_take_the_city_and_keep_its_revenue(self):
        self.arm()
        op = self.declare()
        self.join(op)
        self.assertEqual(supply.inventory(self.militia)["improvised_weapons"], 14)                       # cada um levou uma: saiu do estoque
        shop = self.found(self.person("dono"), "retail", "Loja", 0)
        with mock.patch.object(legal, "tax_city", return_value=("city", self.town)):
            paid = ledger.post_taxed_payment(ledger.player_account(self.people[1].pk).pk, ledger.get_or_create_account(ledger.AccountKind.COMPANY, shop).pk, 10_000, nature=Nature.SALE, tax_rate=D("0.1"),
                                             territory=legal.tax_city(shop), key="venda", reference_kind="t", reference_id=1)
        self.assertTrue(paid.ok, paid)
        op.retention.refresh_from_db()
        self.assertEqual(op.retention.balance, 1_000)                                                     # 19.16: nunca passou pelo caixa da União
        before = ledger.balance_of(self.bank.pk)
        self.turn(2)
        op.refresh_from_db()
        self.assertEqual((op.status, op.control, op.retained_cents), ("victory", D(200), 1_000))
        self.assertEqual(ledger.balance_of(self.bank.pk) - before, 1_000)
        self.assertEqual(Participant.objects.filter(status="finished").count(), 6)
        self.assertEqual(supply.inventory(self.militia)["improvised_weapons"], 14)                       # 19.29: não volta

    def test_unarmed_people_have_no_operational_power(self):
        self.army(4)
        self.arm_army()
        op = self.declare()
        self.join(op)
        self.assertTrue(self.do(self.officer, "mobilize_soldiers", {"operation": op.pk, "quantity": 4}).ok)
        self.turn(3)
        op.refresh_from_db()
        self.assertEqual((op.status, op.control), ("defeat", D(0)))
        self.assertTrue(all(h.detail["militia_power"]["value"] == "0" or D(str(h.detail["militia_power"]["value"])) == 0 for h in op.history.all()))
        self.assertGreater(HospitalStay.objects.count(), 0)
        self.assertEqual(Player.objects.exclude(health=100).filter(pk__in=[p.pk for p in self.people]).count(), 0)                 # 19.32: não reduz a Saúde

    def test_a_battle_wounds_uses_kits_wears_the_army_and_is_reproducible(self):
        self.arm()
        self.army(6, physical=40)
        self.arm_army()
        op = self.declare()
        self.join(op)
        self.do(self.officer, "mobilize_soldiers", {"operation": op.pk, "quantity": 6})
        with mock.patch.object(params, "CASUALTY_BASE", D("0.9")):
            self.turn()
        day = OperationDay.objects.get()
        hurt = day.detail["wounded"]
        self.assertGreater(hurt["militia"]["wounded"], 0)
        self.assertEqual(hurt["militia"]["treated"], hurt["militia"]["wounded"] // 2)
        self.assertEqual(Participant.objects.filter(status="wounded").count(), hurt["militia"]["hospitalized"] + hurt["army"]["hospitalized"])
        self.assertEqual(Participant.objects.exclude(kit_used_on=None).count(), hurt["militia"]["treated"] + hurt["army"]["treated"])
        stay = HospitalStay.objects.first()
        self.assertTrue(6 * 3600 <= stay.until - stay.admitted_at <= 24 * 3600)
        self.assertLess(ArmyState.objects.get().readiness, 1)
        again = formulas.advantage(D(str(day.detail["militia_power"]["value"])), D(str(day.detail["army_power"]["value"])), formulas.dice(day.detail["seed"]))
        self.assertEqual(again["advantage"], day.advantage)
        self.assertIsNone(operations.resolve_day(op.pk, self.clk.now()))                                 # uma vez por dia

    def test_the_stronger_side_usually_wins_but_not_always(self):
        wins = {ratio: sum(formulas.advantage(D(ratio) * 100, D(100), formulas.dice(f"{ratio}:{i}"))["advantage"] > 0 for i in range(400)) for ratio in ("0.5", "1", "1.5", "3")}
        self.assertLess(wins["0.5"], 40)
        self.assertTrue(140 < wins["1"] < 260)
        self.assertTrue(300 < wins["1.5"] < 400)
        self.assertGreater(wins["3"], 390)

    def test_power_follows_the_design_factors(self):
        full = formulas.operational_power(formulas.Side([D(100)] * 10, [D(0)] * 10, 10, 10))
        self.assertEqual(full.value, D(1000))
        half = formulas.operational_power(formulas.Side([D(100)] * 10, [D(0)] * 10, 5, 12))
        self.assertEqual(half.value, D(500))                                                              # excedente não passa de 100%
        self.assertEqual(formulas.operational_power(formulas.Side([D(100)] * 10, [D(0)] * 10, 10, 10), qol=D("0.5")).value, D(1500))     # 19.42
        self.assertEqual(formulas.operational_power(formulas.Side([D(100)] * 10, [D(0)] * 10, 10, 10), qol=D("1.7")).value, D(1000))
        self.assertLess(formulas.fitness(D(10) ** 9), 201)                                                     # 19.20: o veterano extremo


class PeacefulTests(OperationsBase):
    def test_a_peaceful_action_nobody_represses_succeeds_without_fight(self):
        op = self.declare("peaceful")
        self.join(op)
        self.turn(2)
        op.refresh_from_db()
        self.assertEqual((op.status, op.suppression, Player.objects.filter(hospitalized_until__isnull=False).count()), ("victory", D(0), 0))

    def test_soldiers_present_repress_it(self):
        self.army(6)
        op = self.declare("peaceful")
        self.join(op)
        self.do(self.officer, "mobilize_soldiers", {"operation": op.pk, "quantity": 6})
        self.turn(3)
        op.refresh_from_db()
        self.assertEqual((op.status, op.suppression), ("repressed", D(100)))

    def test_success_at_the_seat_of_government_deposes_it_and_the_militia_goes_on(self):
        op = self.declare("peaceful", seat=True)
        self.join(op)
        self.turn(2)
        self.assertEqual(politics.holder(Office.PRESIDENT), self.leader.pk)
        m = Militia.objects.get(pk=self.militia)
        self.assertEqual(m.leader_id, self.people[1].pk)                                                    # o membro mais antigo assume
        from politics.models import Mandate
        self.assertEqual(Mandate.objects.get(holder=self.president).end_reason, "deposed")

    def test_the_resignation_of_the_president_settles_the_crisis(self):
        op = self.declare("peaceful", seat=True)
        self.join(op)
        self.assertTrue(self.do(self.president, "resign_office").ok)
        self.turn()
        op.refresh_from_db()
        self.assertEqual(op.status, "settled")
        self.assertNotEqual(politics.holder(Office.PRESIDENT), self.leader.pk)


class CommandTests(OperationsBase):
    def test_the_chain_of_command_limits_who_can_be_sent(self):
        from geography.models import City
        capital = City.objects.get(pk=self.town)
        self.army(3)
        op = self.declare("peaceful")
        neighbour = City.objects.filter(state=capital.state).exclude(pk=capital.pk).first()
        general = self.person("general")
        self.base_in(neighbour, soldiers=[general, self.person("cabo")])
        Soldier.objects.update(enlisted_at=self.clk.now() - 40 * DAY)
        self.promote(general, Rank.GENERAL)
        self.assertEqual(self.do(self.officer, "mobilize_soldiers", {"operation": op.pk, "quantity": 4}).code, "NOT_ENOUGH_SOLDIERS")
        self.assertEqual(self.do(general, "mobilize_soldiers", {"operation": op.pk, "quantity": 1}).code, "OUTSIDE_COMMAND")          # há Capitão e ele não pediu
        self.assertTrue(self.do(self.officer, "request_reinforcements", {"operation": op.pk}).ok)
        self.assertEqual(self.do(self.officer, "request_reinforcements", {"operation": op.pk}).code, "ALREADY_REQUESTED")
        self.assertTrue(self.do(general, "mobilize_soldiers", {"operation": op.pk, "quantity": 5}).ok)
        self.assertEqual(Participant.objects.filter(side="army").count(), 5)
        self.assertEqual(self.do(general, "leave_army").code, "IN_OPERATION")
        self.assertEqual(self.do(general, "leave_operation").code, "UNDER_ORDERS")
        self.assertEqual(Entry.objects.filter(nature="travel_fee").count(), 0)                             # 19.13: transporte por conta da União

    def test_rookies_and_the_unhealthy_stay_in_the_barracks(self):
        soldiers = self.army(3)
        op = self.declare("peaceful")
        Soldier.objects.filter(player=soldiers[1]).update(enlisted_at=self.clk.now() - 29 * DAY)
        Player.objects.filter(pk=soldiers[2].pk).update(health=59)
        self.assertEqual(operations.available(op, s.soldier_of(self.officer.pk), self.clk.now()), [self.officer.pk])

    def test_who_is_on_the_road_does_not_count(self):
        op = self.declare("peaceful")
        self.join(op)
        self.assertEqual(len(operations.present(op)), PlayerLocation.objects.filter(player__in=self.people, lot_id=op.lot_id).count())
        gone = self.people[2].pk
        Journey.objects.filter(player=gone).delete()
        elsewhere = operations.City.objects.exclude(pk=self.town).first().neighborhoods.first().lots.first()
        Journey.objects.create(player_id=gone, origin_id=op.lot_id, destination=elsewhere, departed_at=self.clk.now(), arrives_at=self.clk.now() + 99 * DAY, cost=0)
        self.turn()
        self.assertEqual(OperationDay.objects.get().militia, 5)


class SupplyTests(OperationsBase):
    def test_training_grows_physical_and_military_specialization_with_the_investment(self):
        rookie = self.army(2)[1]
        before = PlayerSkill.objects.get(player=rookie, skill="physical").level
        res = self.do(rookie, "train")
        self.assertTrue(res.ok, res)
        self.assertEqual(res.detail["efficiency"].value, D("0.5"))                                       # nada investido: o mínimo
        self.assertGreater(PlayerSkill.objects.get(player=rookie, skill="physical").level, before)
        self.assertGreater(Specialization.objects.get(player=rookie, key="military").value, 0)
        self.assertEqual(self.do(self.leader, "train").code, "NOT_A_SOLDIER")
        self.assertEqual(formulas.training_efficiency(D(2_500)).value, D(1))
        self.assertEqual(formulas.training_efficiency(D(10 ** 6)).value, D("1.5"))

    def test_a_member_turns_the_common_inputs_into_equipment(self):
        maker = self.people[1]
        self.assertEqual(self.do(maker, "militia_produce", {"product": "improvised_armor"}).code, "MISSING_INPUTS")
        self.stockpile(self.bank, steel=3, plastic=3)
        self.healthy(maker)
        res = self.do(maker, "militia_produce", {"product": "improvised_armor"})
        self.assertTrue(res.ok, res)
        made = res.detail["produced"]
        self.assertGreaterEqual(made, 1)
        self.assertEqual(supply.inventory(self.militia), {"steel": 3 - made, "plastic": 3 - made, "improvised_armor": made} if made < 3 else {"improvised_armor": 3})
        self.assertEqual(self.do(self.person("fora"), "militia_produce", {"product": "improvised_armor"}).code, "NOT_A_MEMBER")
        self.assertEqual(self.do(maker, "militia_produce", {"product": "bread"}).code, "INVALID_PARAMS")

    def test_upgrades_are_paid_by_the_bank_and_raise_the_limits(self):
        m = Militia.objects.get(pk=self.militia)
        self.assertEqual(s.member_cap(m), 10)
        self.assertTrue(self.do(self.leader, "upgrade_militia", {"facility": "hq"}).ok)
        m.refresh_from_db()
        self.assertEqual((s.member_cap(m), Entry.objects.filter(nature="militia_upgrade").get().amount), (25, 250_000))
        self.assertEqual(self.do(self.people[1], "upgrade_militia", {"facility": "hq"}).code, "NOT_LEADER")

    def test_logistics_shortens_the_trip(self):
        from geography.models import City, Lot
        far = Lot.objects.filter(neighborhood__city__in=City.objects.exclude(pk=self.town)).order_by("-pk").first()
        op, p = self.declare("peaceful"), self.people[1]
        PlayerLocation.objects.filter(player=p).update(lot=far)
        Militia.objects.filter(pk=self.militia).update(logistics=5)
        normal = operations.travel.quote_travel(far, op.lot).duration_seconds
        self.join(op, [p])
        trip = Journey.objects.get(player=p, completed=False)
        self.assertAlmostEqual(trip.arrives_at - trip.departed_at, normal * 0.6, delta=60)                       # a duração é arredondada em segundos inteiros
        Militia.objects.filter(pk=self.militia).update(logistics=1)

    def test_an_anonymous_requisition_moves_goods_and_money_once(self):
        maker = self.person("industrial")
        firm = self.found(maker, "matrix", "Mina Azul", 0)
        price = supply.pricing.limits_of(supply.Product.objects.get(key="wool")).reference
        r = self.do(self.leader, "open_requisition", {"product": "wool", "quantity": 5, "unit_price_cents": int(price)})
        self.assertTrue(r.ok, r)
        self.assertEqual(self.do(self.leader, "open_requisition", {"product": "wool", "quantity": 46, "unit_price_cents": int(price)}).code, "ARSENAL_FULL")
        self.assertEqual(set(supply.listing()[0]), {"requisition", "product", "name", "quantity", "unit_price_cents", "expires_at"})        # nada de milícia
        target = {"requisition": r.detail["requisition"], "company": firm}
        self.assertEqual(self.do(maker, "fill_requisition", target).code, "INSUFFICIENT_STOCK")
        put_stock(firm, "wool", 8, "la")
        filled = self.do(maker, "fill_requisition", target)
        self.assertTrue(filled.ok, filled)
        self.assertEqual(self.do(maker, "fill_requisition", target).code, "REQUISITION_NOT_OPEN")
        self.assertEqual((stock.quantity_of(firm, "wool"), supply.inventory(self.militia)), (3, {}))              # em trânsito
        self.turn()
        self.assertEqual((supply.inventory(self.militia), Requisition.objects.get().status), ({"wool": 5}, "delivered"))
        gross = 5 * int(price)
        self.assertEqual(Entry.objects.filter(nature="sale", reference_kind="requisition").get().amount + Entry.objects.filter(nature="tax_sales", reference_kind="requisition").get().amount, gross)
        self.assertTrue(self.do(self.leader, "open_requisition", {"product": "wool", "quantity": 1, "unit_price_cents": int(price)}).ok)
        self.turn(4)
        self.assertEqual(Requisition.objects.latest("pk").status, "expired")


class InterfaceTests(OperationsBase):
    def page(self, player, name, *args):
        from django.test import Client
        from django.urls import reverse
        c = Client()
        c.force_login(player.user)
        return c.get(reverse(f"web:{name}", args=args))

    def test_the_pages_tell_the_whole_story_of_a_battle_and_keep_the_anonymity(self):
        self.arm()
        self.army(4, physical=60)
        self.arm_army()
        op = self.declare()
        self.assertContains(self.page(self.people[1], "section", "inicio"), "Sua milícia declarou uma ação")
        self.assertContains(self.page(self.officer, "section", "inicio"), "na sua área de comando")
        self.join(op)
        self.do(self.officer, "mobilize_soldiers", {"operation": op.pk, "quantity": 4})
        self.turn(2)
        page = self.page(self.people[1], "operation", op.pk)
        for text in ("Dia a dia", "poder da milícia", "cobertura de armas", "prontidão do Exército", "sorte"):
            self.assertContains(page, text)
        panel = self.page(self.people[1], "section", "militar")
        self.assertContains(panel, "Arsenal")
        self.assertContains(self.page(self.president, "section", "militar"), "Ação #")
        self.assertEqual(self.page(self.president, "operation", 10 ** 6).status_code, 404)

    def test_the_bot_finds_the_same_actions_a_player_has(self):
        import random
        from bots.targets import candidates
        self.army(3)
        op = self.declare("peaceful")
        seen = lambda player, action: candidates(player.pk, action, random.Random(1))                             # noqa: E731
        self.assertEqual(seen(self.people[1], "join_operation"), [{"operation": op.pk}])
        self.assertIn({"operation": op.pk, "quantity": 3}, seen(self.officer, "mobilize_soldiers"))
        self.assertEqual(seen(self.people[1], "mobilize_soldiers"), [])
        self.assertTrue(seen(self.leader, "open_requisition"))
