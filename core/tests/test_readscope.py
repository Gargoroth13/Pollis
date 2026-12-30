"""Leituras guardadas por passada do agendador: valem até a passada acabar e nunca fora dela."""
from django.test import SimpleTestCase

from core.readscope import pass_scope, per_pass


class PassScopeTests(SimpleTestCase):
    def test_a_world_number_is_read_once_per_pass(self):
        reads = []

        @per_pass
        def price(product):
            reads.append(product)
            return len(reads)

        self.assertEqual([price("bread"), price("bread")], [1, 2])          # fora de uma passada, sempre do banco
        with pass_scope():
            self.assertEqual([price("bread"), price("bread"), price("flour")], [3, 3, 4])
        with pass_scope():
            self.assertEqual(price("bread"), 5)                              # passada nova, número novo
