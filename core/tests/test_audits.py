"""Todas as auditorias num lugar: nenhuma fica de fora, e o comando falha quando há problema."""
from io import StringIO
from pathlib import Path
from unittest import mock

from core import audits
from django.conf import settings
from django.core.management import CommandError, call_command
from django.test import TestCase


class AuditAllTests(TestCase):
    def test_every_app_with_an_audit_is_listed(self):
        found = {p.parent.name for p in Path(settings.BASE_DIR).glob("*/audit.py")} - {"catalog"}          # confere definições, não dados do jogo: tem comando próprio (`check_catalog`)
        self.assertEqual(found, set(audits.AUDITS))

    def test_the_command_reports_and_fails_on_a_problem(self):
        out = StringIO()
        call_command("audit_all", "ledger", "schools", stdout=out)
        self.assertIn("ledger: íntegro", out.getvalue())
        bad = {"ok": False, "findings": ["x"], "total": 1, "seconds": 0.0}
        with mock.patch("core.management.commands.audit_all.audit_app", return_value=bad), self.assertRaises(CommandError):
            call_command("audit_all", "ledger", stdout=out)
        with self.assertRaises(CommandError):
            call_command("audit_all", "nada", stdout=out)
