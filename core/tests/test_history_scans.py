"""O custo de uma ação não pode crescer com o tempo de jogo: as leituras do dia usam índice em vez de varrer o histórico (achado num ensaio de 90 dias)."""
from django.db import connection
from django.db.models import Sum
from django.test import TestCase

from companies.models import SalesCapacityUse, SupportWork
from ledger.models import RemunerationRequest


class HistoryScanTests(TestCase):
    def test_reads_of_one_day_never_scan_the_whole_history(self):
        if connection.vendor != "sqlite":
            self.skipTest("o plano do PostgreSQL depende das estatísticas da tabela; o índice é o mesmo")
        for query in (RemunerationRequest.objects.filter(player_id=1, competence_day=1, nature="political_salary").order_by(), SupportWork.objects.filter(kind="salesperson", competence_day=1).order_by(),
                      SalesCapacityUse.objects.filter(competence_day=1).order_by().values("company_id").annotate(n=Sum("quantity"))):
            self.assertIn("USING INDEX", query.explain())
            self.assertNotIn("SCAN", query.explain())
