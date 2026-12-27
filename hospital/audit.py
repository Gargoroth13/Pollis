"""
Auditoria da saúde pública:
  1 refeição comprada no Varejo tem o pagamento real pelo valor registrado   2 a parte do paciente tem o lançamento dela e não passa do teto   3 internação não servida não gastou nada
  4 refeição do estoque tem a saída do estoque com as mesmas unidades e custo   5 atendimento pago por outro governo tem a dívida do Município, do valor exato; pago pelo próprio, nenhuma
"""
from ledger.audit import AuditReport
from ledger.constants import Nature
from ledger.models import Account, Entry, Obligation
from procurement.models import PublicStockMovement

from . import params
from .models import FED, HospitalStay
from .policy import ADVANCE


def audit_hospital() -> AuditReport:
    report = AuditReport()
    n = 0
    city_account = dict(Account.objects.filter(kind="municipality").values_list("owner_id", "pk"))
    for s in HospitalStay.objects.iterator():
        n += 1
        if s.feeding != FED:
            if s.cost_cents or s.units or s.patient_paid_cents:
                report.add(3, "UNSERVED_STAY_SPENT", stay=s.pk)
            continue
        if s.stock_key:
            m = PublicStockMovement.objects.filter(key=s.stock_key).first()
            if m is None or (m.delta, m.value_cents, m.account_id, m.product_id) != (-s.units, -s.cost_cents, s.payer_account_id, s.product_id):
                report.add(4, "MEAL_WITHOUT_STOCK_MOVEMENT", stay=s.pk)
        else:
            paid = sum(Entry.objects.filter(transaction__key=s.ledger_key, from_account_id=s.payer_account_id).values_list("amount", flat=True))
            if paid != s.cost_cents:
                report.add(1, "MEAL_PAYMENT_MISMATCH", stay=s.pk, expected=s.cost_cents, paid=paid)
        share = sum(Entry.objects.filter(transaction__key=f"hospital:{s.pk}:share", nature=Nature.TREATMENT.value).values_list("amount", flat=True))
        if share != s.patient_paid_cents or s.patient_paid_cents * 100 > s.cost_cents * params.COPAY_MAX_PERCENT:
            report.add(2, "PATIENT_SHARE_MISMATCH", stay=s.pk, expected=s.patient_paid_cents, paid=share)
        owed = Obligation.objects.filter(reference_kind=ADVANCE, reference_id=str(s.pk)).first()
        advanced = 0 if s.city_id is None or s.payer_account_id == city_account.get(s.city_id) else s.cost_cents - s.patient_paid_cents
        if (0 if owed is None else owed.amount_due) != advanced or (owed is not None and (owed.debtor_id, owed.creditor_id) != (city_account.get(s.city_id), s.payer_account_id)):
            report.add(5, "ADVANCE_MISMATCH", stay=s.pk, expected=advanced)
    report.stats["stays"] = n
    return report
