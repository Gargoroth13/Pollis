"""Leitura dos ensaios (mandato de 2026-12-27, seção 5): dias, crises, custos e a diferença entre "sem erro" e "sustentável"."""
from bots import assessment as a
from bots import indicators
from inventory.models import FoodBasket, InventoryItem
from ledger import services as ledger
from ledger.tests.base import fund_account
from players.models import Player
from companies.tests.base import CompanyTestCase
from django.test import SimpleTestCase

START = 1_000_000


def shot(elapsed, hospital=0, no_recovery=0, population=100, cities=None, median=1_000, produced=10, states=None):
    return {"at": START + int(elapsed * 86_400), "population": population, "health": {"in_hospital": hospital, "feeding_cost_cents": 0}, "need": {"no_recovery": no_recovery}, "cities": cities or {},
            "wealth": {"median": median}, "food_balance": {"produced_points": produced, "needed_points": 10}, "companies": {"states": states or {"regular": 5}}, "day_public": {"public_spending": 100, "patient_payments": 10, "reimbursements": 5}}


def run(*hospital, offset=0.4, end=None):
    """Um ensaio que começa no meio de um dia: fotos nas viradas e uma no fim, como no jogo."""
    days = [shot(0)] + [shot(offset + i, h) for i, h in enumerate(hospital)]
    return days + ([shot(end, hospital[-1])] if end else [])


class DayTests(SimpleTestCase):
    def test_a_ten_day_run_has_no_eleventh_day(self):
        series = run(*[0] * 9, 50, end=10)                                                       # 10 viradas (0,4 a 9,4) e a foto do fim
        self.assertEqual([d["day"] for d in a.daily(series)], list(range(1, 11)))
        self.assertEqual(a.classify(series)["first_crisis_day"], 10)

    def test_the_shot_minutes_after_the_start_of_old_reports_is_day_one_not_an_extra_day(self):
        series = [shot(0), shot(0.01)] + [shot(i + 0.4) for i in range(10)] + [shot(10)]
        self.assertEqual(max(d["day"] for d in a.daily(series)), 10)
        self.assertEqual(len(a.daily(series)), 10)


class CrisisTests(SimpleTestCase):
    def kind(self, *hospital):
        return a.classify(run(*hospital))["kind"]

    def test_the_four_situations_are_told_apart(self):
        self.assertEqual(self.kind(*[0] * 10), "no_crisis_observed")
        self.assertEqual(self.kind(0, 0, 15, 15, 0, 0, 0, 0), "temporary_crisis")
        self.assertEqual(self.kind(0, 0, 0, 15, 15, 15, 15), "systemic_crisis")
        self.assertEqual(self.kind(0, 15, 0, 0, 0, 15), "systemic_crisis")                         # voltou depois de melhorar
        self.assertEqual(self.kind(0, 0, *[40] * 7), "persistent_collapse")

    def test_a_shortage_in_one_city_is_local(self):
        bad = {"Aurora": {"residents": 20, "without_food_in_reach": 8, "food_on_sale": 0}, "Boa Vista": {"residents": 80, "without_food_in_reach": 0, "food_on_sale": 9}}
        out = a.classify([shot(0), shot(0.5), shot(1.5, cities=bad), shot(2.5, cities=bad), shot(3.5)])
        self.assertEqual((out["kind"], out["cities_with_shortage"]), ("localized_shortage", ["Aurora"]))

    def test_no_technical_error_is_not_sustainability(self):
        self.assertIs(a.classify(run(*[0] * 10))["sustainable"], False)                              # curto demais
        self.assertIs(a.classify(run(*[0] * 30))["sustainable"], True)
        poor = [shot(0)] + [shot(i + 0.4, median=1_000 - i * 10) for i in range(30)]
        self.assertIs(a.classify(poor)["sustainable"], False)
        blind = [{k: v for k, v in s.items() if k != "food_balance"} for s in run(*[0] * 30)]
        self.assertIsNone(a.classify(blind)["sustainable"])                                              # sem a medida, a pergunta fica em aberto

    def test_public_costs_are_gross_refunded_and_net(self):
        self.assertEqual({k: v for k, v in a.public_costs(run(0, 0, 0)).items() if k in ("gross_cents", "refunds_from_people_cents", "net_cents", "between_governments_cents")},
                         {"gross_cents": 300, "refunds_from_people_cents": 30, "net_cents": 270, "between_governments_cents": 15})

    def test_two_shots_of_the_same_day_both_count(self):
        """O ensaio de 90 dias tinha uma foto em 89,5 e outra em 90: as duas caem no dia 90, e os fluxos da primeira sumiam (R$ 7.546,20)."""
        series = run(0, 0, 0, end=3)                                                              # 0,4  1,4  2,4 e 3,0: as duas últimas são do dia 3
        self.assertEqual((len(a.daily(series)), len(series) - 1), (3, 4))
        self.assertEqual(a.public_costs(series)["gross_cents"], 400)


class NeedTests(CompanyTestCase):
    def test_the_reasons_are_separate_and_the_old_case_is_not_hidden_anymore(self):
        """Hospitalizados, com dinheiro, sem loja nenhuma vendendo: antes, zero "sem saída"."""
        people = [self.player, *(self.new_player(f"n{i}") for i in range(3))]
        rich, poor, fed, fine = people
        for p in people:
            ledger.player_account(p.pk)
        fund_account(ledger.player_account(rich.pk), 10_000_000)
        Player.objects.filter(pk__in=[rich.pk, poor.pk]).update(nutrition=0, hospitalized_until=self.clk.now() + 3_600)
        Player.objects.filter(pk=fed.pk).update(nutrition=0)
        from catalog.models import Product
        InventoryItem.objects.create(player=fed, product=Product.objects.get(key="bread"), quantity=3)
        FoodBasket.objects.update(remaining=0)                                                      # a cesta de boas-vindas acabou faz tempo
        need = indicators.snapshot()["need"]
        self.assertEqual({k: need[k] for k in ("in_need", "financial", "no_product", "no_commerce", "physical", "no_recovery")},
                         {"in_need": 2, "financial": 1, "no_product": 2, "no_commerce": 0, "physical": 2, "no_recovery": 2})
