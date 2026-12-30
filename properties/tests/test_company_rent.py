"""Empresa inquilina (R-08) e renovação com reajuste limitado (R-05); mandato do GD de 2026-12-30."""
from companies.models import Company
from contracts import services as contracts
from contracts.models import Contract
from ledger import services as ledger
from legislation.tests.enact import enact
from players import registry
from properties import housing, params, rent, services, sites
from properties.models import CompanyLocation, Unit

from .base import PropertiesBase


class TenantBase(PropertiesBase):
    """O prédio comercial é do `worker`; a loja é inquilina."""

    def setUp(self):
        super().setUp()
        self.keeper = self.new_player("lojista")
        self.shop = self.open_company(self.keeper, "retail")
        self.building = self.built(player=self.worker, kind="commercial_1")
        self.room = Unit.objects.get(building=self.building)
        self.lot_id = self.building.lot_id

    def open_company(self, player, kind):
        from ledger.tests.base import fund_account
        fund_account(ledger.player_account(player.pk), 20_000_000)
        res = registry.execute_action(player.pk, "found_company", {"type": kind, "name": f"{kind} {player.pk}", "owner_salary_cents": 0})
        self.assertTrue(res.ok, res)
        fund_account(ledger.get_or_create_account(ledger.AccountKind.COMPANY, res.detail["company"]), 1_000_000)
        return res.detail["company"]

    def lease(self, ends=3, amount=10_000, **extra):
        li = self.rent_listing(self.room, self.player_ref(self.worker), self.worker, amount, **extra)
        self.assertTrue(li.ok, li)
        res = rent.rent_unit(self.keeper.pk, {"listing": li.detail["rent_listing"], "tenant": self.company_ref(self.shop), "starts_on": self.day0 + 1, "ends_on": self.day0 + ends})
        self.assertTrue(res.ok, res)
        return Contract.objects.get(pk=res.detail["contract"])

    def move_in(self):
        return registry.execute_action(self.keeper.pk, "set_company_location", {"company": self.shop, "lot": self.lot_id})

    def located(self):
        return CompanyLocation.objects.filter(company_id=self.shop).values_list("lot_id", flat=True).first()


class CompanyTenantTests(TenantBase):
    def test_a_shop_rents_the_building_pays_and_leaves_when_the_lease_ends(self):
        self.assertEqual(self.move_in().code, "LOT_NOT_OWNED_BY_COMPANY")
        self.lease(ends=3)
        self.assertEqual(self.move_in().code, "LEASE_NOT_STARTED")
        before = ledger.balance_of(ledger.player_account(self.worker.pk).pk)
        self.go_day(1)
        self.assertTrue(self.move_in().ok)
        self.assertEqual(self.located(), self.lot_id)
        self.assertEqual(ledger.balance_of(ledger.player_account(self.worker.pk).pk) - before, 10_000)
        self.go_day(5)
        self.assertIsNone(self.located())                                                       # acabou o prazo: desocupou
        self.assertIsNone(housing.lease_of_lot(self.lot_id))

    def test_only_a_company_that_fits_can_rent_it_and_nobody_lives_there(self):
        li = self.rent_listing(self.room, self.player_ref(self.worker), self.worker)
        target = lambda who: {"listing": li.detail["rent_listing"], "tenant": who, "starts_on": self.day0 + 1, "ends_on": self.day0 + 3}                       # noqa: E731
        self.assertEqual(rent.rent_unit(self.keeper.pk, target(self.player_ref(self.keeper))).code, "TENANT_MUST_BE_COMPANY")
        farm = self.open_company(self.keeper2(), "matrix")
        self.assertEqual(rent.rent_unit(self.other.pk, target(self.company_ref(farm))).code, "LOT_HAS_BUILDING")          # fazenda não ocupa sala
        Company.objects.filter(pk=self.shop).update(stars=2)
        self.assertEqual(rent.rent_unit(self.keeper.pk, target(self.company_ref(self.shop))).code, "BUILDING_LEVEL_TOO_LOW")
        Company.objects.filter(pk=self.shop).update(stars=1)
        self.assertEqual(housing.set_residence(self.worker.pk, self.room.pk).code, "NOT_RESIDENTIAL")

    def keeper2(self):
        self.other = self.new_player("fazendeiro")
        return self.other

    def test_who_does_not_pay_beyond_the_tolerance_is_out(self):
        self.lease(ends=20, max_failures=2)
        self.go_day(1)
        self.move_in()
        account = ledger.get_or_create_account(ledger.AccountKind.COMPANY, self.shop)
        ledger.transfer(account.pk, ledger.player_account(self.keeper.pk).pk, ledger.available_of(account.pk), ledger.Nature.DONATION, key="esvazia", reference_kind="test", reference_id="1")
        self.go_day(3)
        self.assertIsNone(self.located())
        self.assertIsNone(housing.lease_of_lot(self.lot_id))

    def test_the_sale_of_the_building_keeps_the_tenant(self):
        c = self.lease(ends=20)
        self.go_day(1)
        self.move_in()
        li = services.list_property(self.worker.pk, self.lot_id, self.player_ref(self.worker), 50_000)
        res = services.buy_property(self.boss.pk, li.detail["listing"], self.player_ref(self.boss))
        self.assertTrue(res.ok, res)
        self.assertEqual(self.located(), self.lot_id)
        c.refresh_from_db()
        self.assertEqual(list(c.current_parties()[:2]), ["player", self.boss.pk])

    def test_a_bankrupt_tenant_leaves(self):
        self.lease(ends=20)
        self.go_day(1)
        self.move_in()
        contracts.terminate_for_bankruptcy(self.shop, self.clk.now())
        services.release_for_bankruptcy(self.shop, self.clk.now())
        self.assertIsNone(self.located())
        self.assertIsNone(housing.lease_of_lot(self.lot_id))

    def test_the_owner_company_cannot_occupy_what_it_leased_nor_lease_what_it_occupies(self):
        self.lease()
        self.assertIsNone(sites.leave_if_not_entitled(self.lot_id))
        self.assertEqual(self.rent_listing(self.room, self.player_ref(self.worker), self.worker).code, "UNIT_LEASED")


class RenewalTests(TenantBase):
    def renew(self, contract, amount, ends, who=None, party=None):
        return registry.execute_action((who or self.worker).pk, "renew_rent", {"contract": contract.pk, "party": party or self.player_ref(self.worker), "amount": amount, "ends_on": self.day0 + ends})

    def test_the_increase_is_capped_by_law_and_the_tenant_stays(self):
        c = self.lease(ends=40)
        self.go_day(1)
        self.move_in()
        self.assertEqual(self.renew(c, 10_000, 80).code, "TOO_EARLY_TO_RENEW")
        self.go_day(40 - params.RENT_RENEWAL_WINDOW_DAYS)
        res = self.renew(c, 11_001, 80)
        self.assertEqual((res.code, res.detail["highest"]), ("RENT_INCREASE_ABOVE_LAW", 11_000))                          # 10%, o padrão da lei
        enact("rent_control", {"percent": 0}, self.worker.pk)
        self.assertEqual(self.renew(c, 10_001, 80).code, "RENT_INCREASE_ABOVE_LAW")
        enact("rent_control", {"percent": 5}, self.worker.pk)
        proposed = self.renew(c, 10_500, 80)
        self.assertTrue(proposed.ok, proposed)
        self.assertEqual(self.renew(c, 10_500, 80).code, "RENEWAL_ALREADY_PROPOSED")
        new = proposed.detail["contract"]
        accepted = registry.execute_action(self.keeper.pk, "accept_contract", {"contract": new, "party": self.company_ref(self.shop)})
        self.assertTrue(accepted.ok, accepted)
        self.go_day(42)
        self.assertEqual(self.located(), self.lot_id)                                                                      # do antigo para o novo sem sair do prédio
        self.assertEqual(housing.lease_of_lot(self.lot_id).pk, new)

    def test_a_short_lease_does_not_go_up(self):
        c = self.lease(ends=5)
        self.go_day(1)
        self.assertEqual(self.renew(c, 10_001, 60).detail["highest"], 10_000)
        self.assertTrue(self.renew(c, 9_000, 60).ok)                                                                        # baixar pode sempre
