"""Põe estoque direto numa empresa de teste, sem passar pela permissão de compra (quem testa outra coisa não precisa produzir de verdade)."""
from django.db import transaction

from catalog.services import get_product
from companies import stock
from companies.constants import StockOperation
from companies.models import Company
from core import clock


def put_stock(company_id, product, quantity, key):
    with transaction.atomic():
        res = stock.apply_locked(Company.objects.select_for_update().get(pk=company_id), get_product(product), quantity, StockOperation.PURCHASE, origin="test",
                                 destination=f"company:{company_id}", key=f"put:{key}", reference_kind="test", reference_id=key, at=clock.now())
    assert res.ok, res
    return res
