"""IPTU (R-04; mandato do GD de 2026-12-30): desligado no jogo; ligado num ensaio, cobra uma vez por período, da cidade do imóvel, e a dívida de quem não tem caixa fica registrada."""
from core import experimental
from ledger import services as ledger
from ledger.constants import AccountKind, Nature
from ledger.models import Entry, Obligation
from legislation.tests.enact import enact
from properties import params, tax, valuation

from .base import PropertiesBase

ON = {tax.EXPERIMENT: True}


class PropertyTaxTests(PropertiesBase):
    def setUp(self):
        super().setUp()
        self.house = self.built(player=self.worker, kind="low_density_simple")
        self.day = tax.next_charge_day(self.day0)

    def charge(self, day=None):
        return tax.charge(self.day if day is None else day, self.clk.now())

    def test_the_game_charges_nothing_until_it_is_turned_on(self):
        self.assertFalse(tax.enabled())
        self.go_day(self.day - self.day0 + 1)
        self.assertFalse(Entry.objects.filter(nature=Nature.TAX_PROPERTY.value).exists())
        with experimental.experiment(ON):
            self.assertTrue(tax.enabled())

    def test_the_bill_is_the_value_times_the_yearly_rate_for_the_days(self):
        value = valuation.value_of(self.house.lot_id, self.clk.now())[0]
        self.assertEqual(int(tax.bill(self.house.lot_id).value), int(value * params.PROPERTY_TAX_PERIOD_DAYS * 1 / 100 / 365))
        enact("property_tax", {"percent": 50}, self.worker.pk)
        self.assertEqual(int(tax.bill(self.house.lot_id).value), int(value * params.PROPERTY_TAX_PERIOD_DAYS / 2 / 365))

    def test_it_goes_to_the_city_once_per_period(self):
        with experimental.experiment(ON):
            before = ledger.balance_of(ledger.get_or_create_account(AccountKind.MUNICIPALITY, self.house.lot.neighborhood.city_id).pk)
            amount = int(tax.bill(self.house.lot_id).value)
            self.assertGreater(amount, 0)
            self.go_day(self.day - self.day0)
            entry = Entry.objects.get(nature=Nature.TAX_PROPERTY.value)
            self.assertEqual((entry.amount, entry.to_account.kind), (amount, "municipality"))
            again = self.charge()
            self.assertEqual(again, {"charged": 0, "owed": 0, "cents": 0})                       # repetir não cobra de novo
            self.assertEqual(ledger.balance_of(entry.to_account_id) - before, amount)
            self.assertTrue(entry.explained)

    def test_who_has_no_money_owes_it(self):
        account = ledger.player_account(self.worker.pk)
        ledger.transfer(account.pk, ledger.union_account().pk, ledger.available_of(account.pk), Nature.DONATION, key="esvazia", reference_kind="test", reference_id="1")
        out = self.charge()
        self.assertEqual((out["charged"], out["owed"]), (0, 1))
        ob = Obligation.objects.get(nature=Nature.TAX_PROPERTY.value)
        self.assertEqual((ob.debtor_id, ob.creditor.kind, ob.amount_due), (account.pk, "municipality", out["cents"]))
        self.assertEqual(self.charge()["owed"], 0)
