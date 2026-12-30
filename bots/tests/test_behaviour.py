"""A medida de comportamento conta só as situações em que o Bot podia escolher, e separa "não aconteceu" de "não fez"."""
import random
from collections import Counter
from unittest import mock

from bots import behaviour, business, memory, model, population, targets, tuning, visible
from bots.models import BotDecisionLog
from bots.policy import Context, HybridPolicy
from catalog.loader import sync_catalog
from catalog.models import Product
from companies.models import Application, Company, Position, ProductionLine, StockItem
from companies.services import company_account
from companies.tests.test_retail import RetailBase
from geography.models import Lot
from ledger import services as ledger
from ledger.money import competence_day_of
from market.models import MarketTransaction, Offer
from players import registry
from players.tests.base import PlayerTestCase
from properties.models import CompanyLocation


class BehaviourTests(PlayerTestCase):
    def setUp(self):
        super().setUp()
        self.run_ = population.start_run("b", target_population=1, creation_interval_real_seconds=1, global_seed=1)
        self.bot = population.create_bot(self.run_)
        self.n = 0

    def log(self, action, code="OK", nutrition=20, available=("consume", "study"), **seen):
        self.n += 1
        BotDecisionLog.objects.create(bot=self.bot, at=self.clk.now(), eval_no=self.n, decision_seed=1, game_version="t", model_version="t", goal="wealth", chosen_action=action, result_code=code,
                                      observation={"nutrition": str(nutrition), "employed": False, "food_units": 1, **seen}, available_actions={a: True for a in available}, exploration={"kind": "exploit"}, reward=1)

    def test_rates_count_only_the_choices_that_existed(self):
        self.log("consume")
        self.log("study")
        self.log("study", available=("study",))                       # com fome, mas sem comida para escolher: não conta
        self.log("study", nutrition=90)
        self.clk.advance(days=1)
        self.log("study", code="X", nutrition=60)
        self.log("study", code="X", nutrition=60)
        first, second = behaviour.by_day(self.run_)
        self.assertEqual((first["eats_when_hungry"], first["eats_when_full"], first["works_when_employed"]), (0.5, 0.0, None))
        self.assertEqual((second["eats_when_hungry"], second["refused_share"], second["repeated_refusals"]), (None, 1.0, 0.5))

    def test_variety(self):
        self.assertEqual((behaviour.entropy(Counter(a=5)), behaviour.entropy(Counter(a=5, b=5))), (0.0, 1.0))


class AgentTests(PlayerTestCase):
    """O agente não pode ficar parado de fome com comida na mão, e vê o produto do anúncio como qualquer jogador."""

    def context(self, targets):
        return Context("wealth", memory.new_memory("casual", random.Random(1)), lambda a: targets.get(a, []))

    def test_an_action_far_down_the_list_is_still_found_before_giving_up(self):
        mask = {a: {"available": True, "target_required": True} for a in ("apply_position", "bid_auction", "buy_property", "cast_vote", "create_offer", "hire_teacher", "rent_unit")}
        d = HybridPolicy({}, "NN-001").decide({"nutrition": "90"}, mask, random.Random(3), self.context({"rent_unit": [{"listing": 1}]}))
        self.assertEqual(d.action_id, "rent_unit")
        self.assertIsNone(HybridPolicy({}, "NN-001").decide({"nutrition": "90"}, mask, random.Random(3), self.context({})))

    def test_actions_without_a_target_do_not_hide_what_the_situation_asks_for(self):
        """Ensaio de 2026-12-27: o Dono com fome, dinheiro e loja aberta estudava, porque quatro ações nunca feitas (e sem alvo) ocupavam todas as consultas."""
        phantoms = ("bid_auction", "cast_vote", "choose_provisional_president", "distribute_profit", "register_candidacy")
        mask = {**{a: {"available": True, "target_required": True} for a in (*phantoms, "buy_offer")}, "study": {"available": True, "target_required": False}}
        weights = {"study": {"bias": -0.5}, "buy_offer": {"bias": -1.0}}
        ctx = self.context({"buy_offer": [{"offer": 1, "quantity": 1}]})
        ctx.memory["traits"]["exploration"] = 0.0
        self.assertEqual(HybridPolicy(weights, "x").decide({"at": 100, "nutrition": "4", "money_cents": 5_000}, mask, random.Random(1), ctx).action_id, "buy_offer")
        known, asked = set(ctx.memory["empty"]), []
        self.assertTrue(known and known <= set(phantoms))
        again = Context("wealth", ctx.memory, lambda a: asked.append(a) or [])
        HybridPolicy(weights, "x").decide({"at": 200, "nutrition": "90"}, mask, random.Random(1), again)
        self.assertFalse(known & set(asked))                                    # acabou de procurar e não achou: não procura de novo

    def test_hunger_is_a_starting_point_that_the_model_can_override(self):
        hungry, full = {"nutrition": "4", "food_units": 1}, {"nutrition": "90", "food_units": 1}
        mask = {a: {"available": True, "target_required": False} for a in ("consume", "study")}
        rank = lambda obs, w: HybridPolicy(w, "x").rank(obs, mask, self.context({}))[0][1]
        self.assertEqual(rank(hungry, {}), "consume")
        self.assertEqual(rank(hungry, {"study": {"bias": 2.0}}), "study")
        self.assertEqual((tuning.instinct(full, "consume"), tuning.instinct({"nutrition": "4"}, "consume")), (-tuning.get("waste"), 0.0))        # bem alimentado, comer desperdiça
        self.assertGreater(tuning.instinct({"nutrition": "4"}, "buy_offer"), 0)

    def test_the_model_sees_the_product_and_never_the_seller(self):
        sync_catalog()
        visible.forget()
        owner = self.new_player("dona")
        company = Company.objects.create(name="Padaria", type="retail", stars=1, founder_id=owner.pk, founded_at=0, founding_cost=1, founding_sequence=1)
        offer = Offer.objects.create(company=company, product=Product.objects.get(key="bread"), unit_price_cents=1, quantity=1, remaining=1, created_by=1, created_at=0)
        target = {"offer": offer.pk, "quantity": 1, "buyer": {"kind": "player", "id": 1}}
        self.assertEqual(model.target_features(visible.enrich(target)), {"good=bread": 1.0, "quantity~": model._money(1)})
        self.assertNotIn("good", target)

    def test_the_knobs_are_restored_after_a_rehearsal(self):
        with tuning.override({"discount": 0.5}):
            self.assertEqual(tuning.get("discount"), 0.5)
        self.assertEqual(tuning.active(), tuning.DEFAULTS)
        with self.assertRaises(ValueError), tuning.override({"sorte": 1}):
            pass


class OwnerTests(PlayerTestCase):
    """O Dono percebe mercadoria parada e equipe sem insumo; a heurística leva a anunciar e a repor, e o aprendizado pode vencê-la."""

    def setUp(self):
        super().setUp()
        sync_catalog()
        self.owner, self.staff = self.new_player("dona"), self.new_player("empregado")
        self.mill = self.company("industrial", 1, "flour", "worker")
        self.shop = self.company("retail", 2, None, "salesperson")

    def company(self, kind, sequence, product, position):
        c = Company.objects.create(name=kind, type=kind, stars=1, founder_id=self.owner.pk, founded_at=0, founding_cost=1, founding_sequence=sequence)
        Position.objects.create(company=c, kind="owner", status="filled", holder=self.owner, salary=0, created_at=0)
        if product:
            ProductionLine.objects.create(company=c, product=Product.objects.get(key=product), changes=1)
        if kind == "industrial":                                    # um jogador só ocupa um cargo pago: a loja começa sem Vendedor
            Position.objects.create(company=c, kind=position, status="filled", holder=self.staff, salary=1, created_at=0, hired_at=0)
        return c

    def put(self, company, product, quantity):
        StockItem.objects.create(company=company, product=Product.objects.get(key=product), quantity=quantity)

    def test_what_the_owner_notices(self):
        both = [self.mill.pk, self.shop.pk]
        self.assertEqual(business.needs(both)[:4], (set(), {self.mill.pk}, {self.shop.pk}, set()))          # moinho com gente e sem trigo; loja sem Vendedor precisa contratar, não repor
        self.put(self.mill, "wheat", 100)
        self.assertEqual(business.needs(both)[:2], (set(), set()))                   # insumo não é mercadoria
        self.put(self.mill, "flour", 30)
        self.assertEqual(business.needs(both)[:2], ({self.mill.pk}, set()))
        self.assertFalse(any(business.needs([])))
        vacancy = Position.objects.create(company=self.shop, kind="salesperson", status="open", salary=1, created_at=0)
        self.assertEqual(business.needs(both)[2:4], (set(), set()))                   # a vaga está aberta: é esperar
        Application.objects.create(position=vacancy, applicant=self.staff, created_at=0)
        self.assertEqual(business.needs(both)[2:4], (set(), {self.shop.pk}))          # há candidato: é responder

    def test_noticing_pushes_towards_offering_and_buying(self):
        self.assertEqual([tuning.instinct({"nutrition": "90", **seen}, a) for seen, a in (({"companies_to_sell": 1}, "create_offer"), ({"companies_to_supply": 1}, "buy_offer"), ({"companies_to_hire": 1}, "open_position"), ({}, "create_offer"))],
                         [tuning.get("business")] * 3 + [0.0])
        self.assertEqual((tuning.instinct({"employed": True}, "work"), tuning.instinct({"employed": False}, "work")), (tuning.get("job"), 0.0))

    def test_a_company_without_cash_for_wages_trims_the_repeated_role(self):
        second = self.new_player("outro")
        with mock.patch.object(business, "_bleeding", return_value=True):
            self.assertEqual(business.needs([self.mill.pk]).trim, set())                 # um operário só: sem ele a empresa para
            extra = Position.objects.create(company=self.mill, kind="worker", status="filled", holder=second, salary=1, created_at=0, hired_at=0)
            self.assertEqual(business.needs([self.mill.pk]).trim, {self.mill.pk})
            found = targets._dismiss(targets.View(self.owner.pk, random.Random(1), self.clk.now()))
        self.assertIn({"position": extra.pk}, found)
        self.assertEqual(business.needs([self.mill.pk]).trim, set())                     # nunca pagou salário: não está sangrando

    def test_a_full_warehouse_is_not_an_idle_company(self):
        """Num ensaio de 40 Bots, a única padaria do país trocou pão por cimento com 497 pães no estoque e 40 pessoas internadas com fome."""
        ProductionLine.objects.filter(company=self.mill).update(selected_at=self.clk.now() - 10 * 86_400)
        self.assertTrue(business.idle(self.mill.pk, self.clk.now()))
        self.put(self.mill, "flour", 400)
        self.assertFalse(business.idle(self.mill.pk, self.clk.now()))

    def test_inputs_are_not_offered_for_sale(self):
        self.put(self.mill, "wheat", 100)
        self.put(self.mill, "flour", 30)
        view = targets.View(self.owner.pk, random.Random(1), self.clk.now())
        self.assertEqual({t["product"] for t in targets.ENUMERATORS["create_offer"](view)}, {"flour"})

    def test_a_working_line_is_kept_and_an_idle_one_follows_the_shortage(self):
        """Padaria parada, sem Pão à venda e com Farinha anunciada: a escolha é um alimento que dá para fazer já."""
        ProductionLine.objects.filter(company=self.mill).update(selected_at=self.clk.now())
        options = lambda: {t["product"] for seed in range(5) for t in targets.ENUMERATORS["set_production"](targets.View(self.owner.pk, random.Random(seed), self.clk.now())) if t["company"] == self.mill.pk}
        self.assertEqual(options(), set())                                       # acabou de escolher: não se mexe
        self.clk.advance(days=3)
        Offer.objects.create(company=self.shop, product=Product.objects.get(key="flour"), unit_price_cents=1, quantity=50, remaining=50, created_by=1, created_at=0)
        self.assertIn("bread", business.in_short_supply())
        with mock.patch.object(targets, "FOLLOW_SHORTAGE", 1):
            self.assertEqual(options(), {k for k in business.in_short_supply() if business.can_start(k) and k != "flour"} & options())
            self.assertIn("bread", options())
        Offer.objects.create(company=self.shop, product=Product.objects.get(key="bread"), unit_price_cents=1, quantity=50, remaining=50, created_by=1, created_at=0)
        self.assertNotIn("bread", business.in_short_supply())

    def test_the_land_of_a_working_company_is_not_for_sale(self):
        view = targets.View(self.owner.pk, random.Random(1), self.clk.now())
        lots = list(Lot.objects.order_by("pk")[:2])
        titles = [{"lot": x.pk, "owner": {"kind": "company", "id": self.mill.pk}} for x in lots]
        CompanyLocation.objects.create(company=self.mill, lot=lots[0], since=0)
        with mock.patch.object(targets, "_titles", return_value=titles):
            self.assertEqual({t["lot"] for t in targets.ENUMERATORS["list_property"](view)}, {lots[1].pk})
            self.assertEqual({t["lot"] for t in targets.ENUMERATORS["change_lot_use"](view)}, {lots[1].pk})


class PlanningTests(PlayerTestCase):
    """Mandato de 2026-12-27, seção 6: distorção do reward de estudo, planejamento e respostas a contrato."""

    def test_studying_forever_stops_paying(self):
        from bots import rewards
        obs = lambda level: {"skill_intelligence": level, "skill_physical": level, "skill_charisma": level, "nutrition": 100, "health": 100}                    # noqa: E731
        novice = rewards.components(obs(0), "study", True, obs(1), {})
        veteran = rewards.components(obs(300), "study", True, obs(301), {"actions": {"study": {"n": 900}}})
        self.assertGreater(novice["skills"], 0.3)
        self.assertLess(veteran["skills"], 0.02)
        self.assertLess(veteran["education"], novice["education"] / 8)

    def test_a_bot_keeps_money_for_food_and_answers_contracts(self):
        import random
        from bots import targets, tuning
        view = targets.View(self.player.pk, random.Random(1), self.clk.now())
        self.assertEqual(view.spare, view.money)                                                       # ninguém vende comida: não há preço para reservar
        cue = lambda action, **seen: tuning.instinct({"nutrition": "95", **seen}, action)                        # noqa: E731
        self.assertGreater(cue("accept_contract", contracts_waiting=1), cue("decline_contract", contracts_waiting=1))
        self.assertEqual(cue("accept_contract"), 0)
        self.assertGreater(cue("fund_company", companies_in_default=1, money_cents=100), 0)
        self.assertEqual(cue("fund_company", companies_in_default=1, money_cents=0), 0)
        self.assertGreater(tuning.instinct({"nutrition": "80", "food_units": 0}, "buy_offer"), 0)

    def test_divergence_goes_from_zero_to_one(self):
        from collections import Counter
        from bots.behaviour import divergence
        a, b = Counter(work=5, study=5), Counter(travel=3)
        self.assertEqual((divergence(a, a), divergence(a, b)), (0.0, 1.0))
        self.assertTrue(0 < divergence(a, Counter(work=5, study=1)) < 1)


class TreasuryTests(RetailBase):
    """Dinheiro preso em ordens parou uma cadeia de alimentos inteira num ensaio de 40 Bots (2026-12-27): as lojas tinham caixa, mas todo ele reservado para produtos que ninguém fabricava."""

    def view(self):
        return targets.View(self.boss.pk, random.Random(1), self.clk.now())

    def order(self, quantity, price):
        res = registry.execute_action(self.boss.pk, "create_order", {"buyer": {"kind": "company", "id": self.shop}, "product": "bread", "quantity": quantity, "unit_price_cents": price})
        self.assertTrue(res.ok, res)
        return res.detail["order"]

    def test_orders_never_lock_more_than_a_quarter_of_the_money(self):
        cash = ledger.available_of(company_account(self.shop).pk)
        with mock.patch.object(business, "on_sale", return_value={"bread": 5}):
            found = [t for t in targets._create_order(self.view()) if t["buyer"] == {"kind": "company", "id": self.shop}]
        self.assertEqual({t["product"] for t in found}, {"bread"})                              # nada do que ninguém vende
        self.assertTrue(all(0 < t["quantity"] * t["unit_price_cents"] <= cash * targets.ORDER_SHARE for t in found))

    def test_a_shop_with_its_cash_tied_up_thinks_of_cancelling(self):
        cash = ledger.available_of(company_account(self.shop).pk)
        order = self.order(1, cash * 9 // 10)
        self.assertEqual(business.tied_up(self.boss.pk, [self.shop], set()), [])                  # não falta nada: é uma escolha do Dono
        self.assertEqual(business.tied_up(self.boss.pk, [self.shop], {self.shop}), [("company", self.shop)])
        self.assertEqual(tuning.instinct({"orders_to_drop": 1}, "cancel_order"), tuning.get("business"))
        self.assertIn({"order": order}, targets._cancel_order(self.view()))

    def test_a_mayor_with_an_empty_hospital_thinks_of_buying_food(self):
        short = {"hospital_short": True}
        self.assertEqual([tuning.instinct(short, a) for a in ("buy_hospital_food", "propose_contract", "study")], [tuning.get("business"), tuning.get("business"), 0.0])
        self.assertEqual(tuning.instinct({}, "buy_hospital_food"), 0.0)

    def test_goods_promised_in_a_contract_are_not_locked_in_offers(self):
        """Ensaio de 2026-12-28: 40 internados, o Município com contrato e dinheiro, a padaria com 486 pães... todos presos nos próprios anúncios."""
        bread = Product.objects.get(key="bread")
        offer = Offer.objects.create(company_id=self.shop, product=bread, unit_price_cents=1_500, quantity=300, remaining=300, created_by=self.boss.pk, created_at=self.clk.now())
        self.assertEqual(business.blocking_offers([self.shop]), [])
        with mock.patch.object(business, "promised", return_value={(self.shop, "bread"): 100}):
            self.assertEqual(business.blocking_offers([self.shop]), [offer.pk])
            self.assertEqual(targets._cancel_offer(self.view()), [{"offer": offer.pk}])
            Offer.objects.filter(pk=offer.pk).update(quantity=100, remaining=100)
            self.assertEqual(business.blocking_offers([self.shop]), [])
            self.assertEqual([t["quantity"] for t in targets._create_offer(self.view()) if t["company"] == self.shop and t["product"] == "bread"], [100])

    def test_the_break_even_price_covers_goods_wages_and_tax(self):
        self.assertIsNone(business.break_even(self.shop, "bread", self.clk.now()))              # ainda não comprou: nada a comparar
        bread, day = Product.objects.get(key="bread"), competence_day_of(self.clk.now())
        common = {"product": bread, "at": self.clk.now(), "competence_day": day}
        MarketTransaction.objects.create(quantity=10, unit_price_cents=900, total_cents=9_000, buyer_kind="company", buyer_id=self.shop, seller_kind="company", seller_id=self.firm, channel="inter_company", ledger_key="c", **common)
        self.assertEqual(business.break_even(self.shop, "bread", self.clk.now()), 948)          # 900 ÷ (1 − 5%) arredondado para cima
        self.assertTrue(registry.execute_action(self.seller.pk, "work").ok)
        MarketTransaction.objects.create(quantity=5, unit_price_cents=1_000, total_cents=5_000, buyer_kind="player", buyer_id=self.boss.pk, seller_kind="company", seller_id=self.shop, channel="retail", ledger_key="v", **common)
        self.assertEqual(business.break_even(self.shop, "bread", self.clk.now()), 1_158)        # + R$ 10 de salário ÷ 5 vendidas
