"""Comunicação entre jogadores (R-07, mandato do GD de 2026-12-30): privacidade, bloqueio, denúncia, limites, contrato e a negociação anônima da requisição (19 §19.11)."""
from accounts.models import Usuario
from catalog.models import Product
from companies.tests.base import CompanyTestCase
from django.test import Client
from ledger import services as ledger
from ledger.tests.base import fund_account
from messaging import params, services as s
from messaging.models import Message, Report, Talk
from military.models import Militia, Requisition
from players import registry


class MessagingBase(CompanyTestCase):
    def setUp(self):
        super().setUp()
        self.ana, self.bia, self.caio = (self.new_player(n) for n in ("ana", "bia", "caio"))

    def say(self, who, to, text="Oi", **extra):
        return registry.execute_action(who.pk, "send_message", {"recipient": to.pk, "text": text, **extra})

    def texts(self, who, other):
        return [m.text for m in s.history(who.pk, other.pk)]


class PrivateTests(MessagingBase):
    def test_two_people_talk_and_nobody_else_reads(self):
        self.assertTrue(self.say(self.ana, self.bia, "  Oi, Bia  ").ok)
        self.say(self.bia, self.ana, "Oi, Ana")
        self.assertEqual(self.texts(self.ana, self.bia), ["Oi, Bia", "Oi, Ana"])
        self.assertEqual((self.texts(self.caio, self.ana), s.conversations(self.caio.pk)), ([], []))
        self.assertEqual((s.unread(self.bia.pk), s.mark_read(self.bia.pk, self.ana.pk), s.unread(self.bia.pk)), (1, 1, 0))
        self.assertEqual([(c["player"], c["unread"]) for c in s.conversations(self.ana.pk)], [(self.bia.pk, 1)])

    def test_history_goes_back_in_pages(self):
        for i in range(6):
            self.say(self.ana if i % 2 else self.bia, self.bia if i % 2 else self.ana, f"m{i}")
        page = s.history(self.ana.pk, self.bia.pk, limit=4)
        self.assertEqual([m.text for m in page], ["m2", "m3", "m4", "m5"])
        self.assertEqual([m.text for m in s.history(self.ana.pk, self.bia.pk, before=page[0].pk, limit=4)], ["m0", "m1"])

    def test_refusals(self):
        code = lambda target: registry.execute_action(self.ana.pk, "send_message", target).code                                                             # noqa: E731
        self.assertEqual(code({"recipient": self.ana.pk, "text": "eu"}), "CANNOT_MESSAGE_YOURSELF")
        self.assertEqual(code({"recipient": 10 ** 9, "text": "x"}), "PLAYER_NOT_FOUND")
        for bad in ("", "   ", "x" * (params.MAX_TEXT + 1), 5, "a\x00b"):
            self.assertEqual(code({"recipient": self.bia.pk, "text": bad}), "INVALID_TEXT", repr(bad)[:20])
        self.assertEqual(code({"recipient": self.bia.pk}), "INVALID_PARAMS")

    def test_a_block_closes_both_ways_without_saying_who_closed(self):
        self.say(self.ana, self.bia)
        self.assertTrue(registry.execute_action(self.bia.pk, "block_player", {"player": self.ana.pk}).ok)
        self.assertEqual((self.say(self.ana, self.bia, "e aí?").code, self.say(self.bia, self.ana).code), ("CANNOT_MESSAGE_PLAYER",) * 2)
        self.assertEqual(self.texts(self.bia, self.ana), ["Oi"])                                                    # o que já foi dito continua no histórico
        self.assertEqual(registry.execute_action(self.bia.pk, "block_player", {"player": self.ana.pk}).code, "ALREADY_BLOCKED")
        self.assertTrue(registry.execute_action(self.bia.pk, "unblock_player", {"player": self.ana.pk}).ok)
        self.assertTrue(self.say(self.ana, self.bia, "voltei").ok)

    def test_spam_is_limited_and_an_answer_opens_the_way(self):
        for i in range(params.MAX_UNANSWERED):
            self.assertTrue(self.say(self.ana, self.bia, f"m{i}").ok)
        self.assertEqual(self.say(self.ana, self.bia, "mais uma").code, "WAIT_FOR_AN_ANSWER")
        self.say(self.bia, self.ana, "calma")
        self.assertTrue(self.say(self.ana, self.bia, "tá").ok)
        self.assertEqual(self.say(self.ana, self.bia, "tá").code, "REPEATED_MESSAGE")
        many = [self.new_player(f"pessoa{i}") for i in range(params.MAX_PER_HOUR)]
        sent = [self.say(self.caio, p) for p in many]
        self.assertEqual({r.code for r in sent}, {"OK", "TOO_MANY_NEW_CONVERSATIONS"})
        self.assertEqual(sum(r.ok for r in sent), params.MAX_NEW_PEOPLE_PER_DAY)
        self.clk.advance(days=2)
        self.assertTrue(self.say(self.caio, many[-1]).ok)

    def test_a_report_carries_only_that_conversation_and_only_staff_decides(self):
        self.say(self.caio, self.ana, "outro assunto")
        self.say(self.bia, self.ana, "primeira")
        self.say(self.bia, self.ana, "ofensa")
        bad = Message.objects.get(text="ofensa").pk
        report = lambda who, m: registry.execute_action(who.pk, "report_message", {"message": m, "reason": "me ofendeu"})                                     # noqa: E731
        self.assertEqual((report(self.caio, bad).code, report(self.bia, bad).code), ("MESSAGE_NOT_FOUND",) * 2)                          # só quem recebeu
        self.assertTrue(report(self.ana, bad).ok)
        self.assertEqual(report(self.ana, bad).code, "ALREADY_REPORTED")
        r = Report.objects.get()
        self.assertEqual([e["text"] for e in r.evidence], ["primeira", "ofensa"])
        common = Usuario.objects.get(player=self.caio) if hasattr(Usuario, "player") else self.caio.user
        with self.assertRaises(PermissionError):
            s.decide(common, r.pk, True)
        staff = Usuario.objects.create(username="adm", is_staff=True)
        self.assertTrue(s.decide(staff, r.pk, True))
        self.assertFalse(s.decide(staff, r.pk, False))                                                               # decidida uma vez

    def test_the_page_escapes_what_players_write_and_belongs_to_the_two(self):
        self.say(self.ana, self.bia, "<script>alert(1)</script>")
        browser = Client()
        browser.force_login(self.bia.user)
        page = browser.get(f"/mensagens/{self.ana.pk}/")
        self.assertEqual(page.status_code, 200)
        self.assertNotIn(b"<script>alert(1)", page.content)
        self.assertIn(b"&lt;script&gt;alert(1)", page.content)
        self.assertEqual(s.unread(self.bia.pk), 0)
        browser.force_login(self.caio.user)
        self.assertNotIn(b"alert(1)", browser.get(f"/mensagens/{self.ana.pk}/").content)
        self.assertEqual(browser.get("/jogo/mensagens/").status_code, 200)


class RequisitionTalkTests(MessagingBase):
    def setUp(self):
        super().setUp()
        self.militia = Militia.objects.create(name="Lobos", leader=self.ana, founder=self.ana, founded_at=0)
        self.req = Requisition.objects.create(militia=self.militia, product=Product.objects.get(key="steel"), quantity=5, unit_price_cents=100, created_at=self.clk.now(), expires_at=self.clk.now() + 86_400)
        for who in (self.bia, self.caio):
            fund_account(ledger.player_account(who.pk), 20_000_000)
        self.farm, self.mill = self.found(self.bia, "matrix", "Fazenda", 0), self.found(self.caio, "industrial", "Usina", 0)

    def talk(self, who, text="Tenho", **extra):
        return registry.execute_action(who.pk, "talk_requisition", {"requisition": self.req.pk, "text": text, **extra})

    def test_both_sides_stay_anonymous(self):
        first, second = self.talk(self.bia, "Tenho 5"), self.talk(self.caio, "Eu também")
        self.assertEqual((first.detail["number"], second.detail["number"]), (1, 2))
        self.assertEqual(self.talk(self.ana, "Qual o prazo?").code, "CHOOSE_WHO_TO_ANSWER")
        self.assertTrue(self.talk(self.ana, "Qual o prazo?", talk=first.detail["talk"]).ok)
        seen = {p.username: s.talks(who.pk) for p, who in ((self.ana.user, self.ana), (self.bia.user, self.bia), (self.caio.user, self.caio))}
        self.assertEqual([len(seen[n]) for n in ("ana", "bia", "caio")], [2, 1, 1])
        self.assertEqual([m["from"] for m in seen["bia"][0]["messages"]], ["interessado nº 1", "quem pediu"])
        self.assertEqual([m["mine"] for m in seen["bia"][0]["messages"]], [True, False])
        everything = repr(seen)
        for name in ("Lobos", "Fazenda", "Usina"):
            self.assertNotIn(name, everything)
        self.assertFalse({"player", "sender", "seller", "recipient"} & {k for rows in seen.values() for t in rows for k in (*t, *t["messages"][0])})
        self.assertEqual((s.conversations(self.ana.pk), self.texts(self.ana, self.bia)), ([], []))                                 # não vaza para a lista comum
        self.assertEqual(Talk.objects.get(number=1).seller_id, self.bia.pk)                                                       # o servidor sabe quem é quem

    def test_only_who_can_supply_talks_and_only_while_it_is_open(self):
        other = self.new_player("curioso")
        self.assertEqual(self.talk(other).code, "NOT_PART_OF_THE_NEGOTIATION")
        mine = self.talk(self.bia).detail["talk"]
        self.assertEqual(self.talk(self.caio, "intruso", talk=mine).code, "NOT_PART_OF_THE_NEGOTIATION")
        Requisition.objects.filter(pk=self.req.pk).update(status="cancelled")
        self.assertEqual(self.talk(self.bia, "e agora?").code, "REQUISITION_NOT_OPEN")

    def test_a_block_does_not_reveal_who_is_on_the_other_side(self):
        registry.execute_action(self.ana.pk, "block_player", {"player": self.bia.pk})
        self.assertTrue(self.talk(self.bia).ok)
        for i in range(params.MAX_UNANSWERED - 1):
            self.assertTrue(self.talk(self.bia, f"m{i}").ok)
        self.assertEqual(self.talk(self.bia, "mais").code, "WAIT_FOR_AN_ANSWER")

    def test_the_reported_line_goes_to_staff_and_the_reporter_still_sees_no_name(self):
        self.talk(self.bia, "ofensa")
        m = Message.objects.get(text="ofensa")
        res = registry.execute_action(self.ana.pk, "report_message", {"message": m.pk, "reason": "ofensa"})
        self.assertTrue(res.ok)
        self.assertEqual(set(res.detail), {"report"})
        self.assertEqual(Report.objects.get().evidence[0]["sender"], self.bia.pk)
