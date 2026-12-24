"""Avaliação objetiva de lote (D-12): mercado válido, senão terreno + construção; o último preço pago não manda."""
from companies import legal
from companies.related import related
from core.timeline import SECONDS_PER_DAY
from geography.models import Lot
from properties import params, valuation
from properties.constants import OwnerKind, TitleReason
from properties.models import Building, TitleEvent

from .base import PropertiesBase


class ValuationTests(PropertiesBase):
    def setUp(self):
        super().setUp()
        lots = Lot.objects.select_related("neighborhood__city").filter(category="residential", building__isnull=True, title_events__isnull=True).order_by("neighborhood__city_id", "pk")
        city = lots.first().neighborhood.city_id
        self.lots = list(lots.filter(neighborhood__city_id=city)[:8])
        self.day = legal.minimum_wage()

    def deal(self, lot, price, frm=(OwnerKind.GOVERNMENT, None), to=None, days_ago=0):
        seq = TitleEvent.objects.filter(lot=lot).count() + 1
        TitleEvent.objects.create(lot=lot, sequence=seq, reason=(TitleReason.AUCTION if frm[0] is OwnerKind.GOVERNMENT else TitleReason.SALE).value, from_kind=frm[0].value, from_id=frm[1],
                                  to_kind=OwnerKind.PLAYER.value, to_id=to or self.player.pk, price_cents=price, ledger_key=f"v:{lot.pk}:{seq}", reference_kind="t", reference_id="1",
                                  at=self.clk.now() - days_ago * SECONDS_PER_DAY)

    def value(self, lot=None):
        return valuation.value_of((lot or self.lots[0]).pk, self.clk.now())

    audit_properties_at_end = False

    def test_without_deals_it_is_land_in_minimum_wage_days(self):
        cents, source, why = self.value()
        self.assertEqual((cents, source), (params.LAND_VALUE_WAGE_DAYS["residential"] * self.day, valuation.PARAMETRIC))
        self.assertEqual(why["explained"]["steps"][0]["key"], "land_days")

    def test_a_building_adds_the_work_it_takes(self):
        Building.objects.create(lot=self.lots[0], kind="low_density_simple", family="residential", units=1, qol_bonus=0, completed_at=0)
        self.assertEqual(self.value()[0], params.LAND_VALUE_WAGE_DAYS["residential"] * self.day + 5 * self.day)          # 50 trabalhos ÷ 10

    def test_enough_unrelated_deals_make_the_median_and_the_last_price_does_not_rule(self):
        self.deal(self.lots[0], 99_000_000)                                                      # o próprio lote, comprado caríssimo
        self.assertEqual(self.value()[1], valuation.PARAMETRIC)
        for lot, price in zip(self.lots[1:4], (100_000, 200_000, 300_000)):
            self.deal(lot, price)
        self.assertEqual(self.value()[:2], (250_000, valuation.MARKET))                          # mediana de 4 negócios

    def test_wash_sales_and_old_sales_do_not_count(self):
        for lot in self.lots[1:4]:
            self.deal(lot, 5_000_000, frm=(OwnerKind.PLAYER, self.player.pk), to=self.player.pk)
        self.assertEqual(self.value()[1], valuation.PARAMETRIC)
        for _ in range(5):
            self.deal(self.lots[5], 7_000_000)                                                   # um lote só, revendido: vale uma vez
        self.assertEqual(self.value()[1], valuation.PARAMETRIC)
        for lot in self.lots[1:4]:
            self.deal(lot, 9_000_000, days_ago=100)
        self.assertEqual(self.value()[1], valuation.PARAMETRIC)

    def test_related_parties_share_a_controller(self):
        self.assertTrue(related(("player", self.player.pk), ("player", self.player.pk)))
        self.assertFalse(related(("government", None), ("player", self.player.pk)))
