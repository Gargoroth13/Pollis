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


def put_stars(company_id, stars):
    """Leva a empresa a `stars` com melhorias pagas de verdade (dinheiro de teste), sem as exigências de prédio: quem testa outra coisa não precisa construir um."""
    from companies.models import CompanyUpgrade
    from companies.services import company_account
    from companies.upgrades import REFERENCE_KIND, cost_of
    from ledger import services as ledger
    from ledger.constants import Nature
    from ledger.tests.base import fund_account
    company = Company.objects.get(pk=company_id)
    for n in range(company.stars + 1, stars + 1):
        if CompanyUpgrade.objects.filter(company_id=company_id, stars=n).exists():
            continue
        cents, key = int(cost_of(company.type, n).value), f"{REFERENCE_KIND}:{company_id}:{n}"
        fund_account(company_account(company_id), cents)
        assert ledger.transfer(company_account(company_id).pk, ledger.union_account().pk, cents, Nature.COMPANY_UPGRADE, key=key, reference_kind=REFERENCE_KIND, reference_id=f"{company_id}:{n}").ok
        CompanyUpgrade.objects.create(company_id=company_id, stars=n, cost=cents, ledger_key=key, actor=company.founder_id, at=clock.now())
    Company.objects.filter(pk=company_id).update(stars=stars)
