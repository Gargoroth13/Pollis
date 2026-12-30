"""Campanha de saúde pública (11 §11.6; R-06, mandato do GD de 2026-12-30): desligada no jogo; ligada num ensaio, passa pelo processo das leis, reserva o dinheiro, encurta internações e expira."""
from decimal import Decimal

from core import experimental
from geography.models import City, State
from ledger import services as ledger
from ledger.constants import Nature
from ledger.models import Entry
from ledger.tests.base import fund_account, install_test_role
from legislation import campaigns, catalog, proposals
from legislation.audit import audit_legislation
from legislation.models import Campaign, Law, Proposal
from players import rules
from players.balance import get_balance
from travel.models import PlayerLocation

from .base import DAY, FRI_BEFORE, NEXT_MON, LegislationBase

VALUES = {"percent": "50", "days": 30}


class CampaignTests(LegislationBase):
    audit_at_end = False                                       # `force` pula a votação; o caminho inteiro, com a auditoria, está em `test_the_whole_process`

    def setUp(self):
        super().setUp()
        install_test_role(self)
        campaigns.register_family()
        on = experimental.experiment({campaigns.EXPERIMENT: True})
        on.__enter__()
        self.addCleanup(on.__exit__, None, None, None)
        self.state = State.objects.create(name="Um", index=1) if not State.objects.exists() else State.objects.order_by("pk").first()
        self.key = f"campaign_health:state-{self.state.pk}"
        self.union = ledger.union_account()
        fund_account(self.union, 100_000_000)

    def force(self, key=None, values=VALUES, when=None):
        """A pauta já aprovada entra em vigor: o processo até aqui é o das leis e tem os testes dele."""
        now = self.clk.now() if when is None else when
        p = Proposal.objects.create(author_id=self.president_id, law_key=key or self.key, scope=f"law:{key or self.key}", kind="change", params=values, created_at=now, discussion_ends_at=now, status="awaiting", deadline_at=now, force_at=now)
        from legislation.process import _enter_force
        _enter_force(p, now)
        return Campaign.objects.get(proposal=p)

    def test_the_game_has_no_campaign_until_it_is_turned_on(self):
        with experimental.experiment({}):
            self.assertEqual((catalog.family_keys("campaign_health"), catalog.get(self.key)), ([], None))
            self.assertEqual(proposals.create_proposal(self.president_id, {"law": self.key, "params": VALUES}).code, "UNKNOWN_LAW")
        self.assertIn(self.key, catalog.family_keys("campaign_health"))

    def test_each_office_has_its_reach(self):
        ask = lambda who, key: proposals.new_proposal_refusal(who, {"law": key, "params": VALUES})                                       # noqa: E731
        self.assertIsNone(ask(self.president_id, self.key))
        self.assertEqual(ask(self.president_id, "campaign_health:national").code, "CAMPAIGN_SCOPE_NOT_ALLOWED")
        self.assertIsNone(ask(self.seats[0], "campaign_health:national"))
        self.assertEqual(ask(self.seats[0], self.key).code, "CAMPAIGN_SCOPE_NOT_ALLOWED")
        self.assertNotIn(ask(self.other.pk, self.key).code, ("OK", "CAMPAIGN_SCOPE_NOT_ALLOWED"))                        # quem não tem cargo é recusado antes
        self.assertIsNone(proposals.new_proposal_refusal(self.president_id, {"law": self.key, "params": {"percent": "10", "days": 7}}))      # o padrão também é uma campanha: não é "nada mudou"

    def test_the_cost_follows_the_design_formula(self):
        self.assertEqual(int(campaigns.cost(1, 30, Decimal(0)).value), 1_000_000)
        self.assertEqual(int(campaigns.cost(3, 90, Decimal(50)).value), 1_000_000 * 3 * 3 * 2)
        self.assertEqual(int(campaigns.cost(1, 30, Decimal(100)).value), 4_000_000)

    def test_it_reserves_shortens_stays_and_then_spends_and_expires(self):
        free = ledger.available_of(self.union.pk)
        c = self.force()
        self.assertEqual((c.status, c.cost_cents, free - ledger.available_of(self.union.pk)), ("active", 2_000_000, 2_000_000))
        self.assertFalse(Law.objects.filter(key=self.key).exists())                                                    # pauta temporária não vira lei permanente
        city = City.objects.filter(state=self.state).order_by("pk").first()
        now = self.clk.now()
        self.assertEqual(campaigns.stay_reduction(city.pk, now), Decimal("0.5"))
        self.assertIsNone(campaigns.stay_reduction(city.pk, now + 31 * DAY))
        lot = PlayerLocation.objects.filter(lot__neighborhood__city=city).first()
        player = lot.player if lot is not None else self.other
        PlayerLocation.objects.filter(player=player).update(lot=city.neighborhoods.first().lots.first())
        full = get_balance().hospitalization_duration_seconds
        player.health = Decimal(0)
        rules.update_health_flags(player, now, get_balance())
        self.assertEqual((player.hospitalized_until - now, player.hospitalized_since), (full // 2, now))
        self.assertEqual(campaigns.finish_due(now + 29 * DAY), 0)
        self.assertEqual(campaigns.finish_due(now + 30 * DAY), 1)
        self.assertEqual(Entry.objects.get(nature=Nature.CAMPAIGN_COST.value).amount, 2_000_000)
        self.assertEqual(free - ledger.available_of(self.union.pk), 2_000_000)
        self.assertEqual(campaigns.stay_reduction(city.pk, now + DAY), Decimal("0.5"))                                     # quem foi internado ANTES do fim segue com a duração que teve
        self.assertFalse([f for f in audit_legislation().findings if "CAMPAIGN" in f["code"]])

    def test_the_whole_process(self):
        self.clk.set(FRI_BEFORE)
        pid = self.pid(proposals.create_proposal(self.president_id, {"law": self.key, "params": VALUES}))
        self.go(NEXT_MON)
        self.vote_all(pid, ["yes"] * 5)
        for day in range(1, 22):
            self.go(NEXT_MON + day * DAY)
        c = Campaign.objects.get(proposal=pid)
        self.assertEqual((c.status, c.percent, c.units), ("active", Decimal(50), 1))
        self.assertTrue(audit_legislation().ok, audit_legislation().findings)
        campaigns.finish_due(c.ends_at)
        self.assertTrue(audit_legislation().ok, audit_legislation().findings)

    def test_without_free_cash_it_does_not_start(self):
        ledger.transfer(self.union.pk, ledger.player_account(self.other.pk).pk, ledger.available_of(self.union.pk) - 100, Nature.DONATION, key="esvazia", reference_kind="test", reference_id="1")
        c = self.force()
        self.assertEqual((c.status, c.hold_id), ("unfunded", None))
        self.assertIsNone(campaigns.stay_reduction(City.objects.filter(state=self.state).first().pk, self.clk.now()))

    def test_two_campaigns_do_not_overlap(self):
        self.force()
        self.assertEqual(self.force("campaign_health:national").status, "conflict")
        self.assertEqual(self.force("campaign_health:national", when=self.clk.now() + 31 * DAY).status, "active")
