"""
Auditoria das internações: 1 refeição servida tem pagamento real pelo valor registrado; 2 a parte do paciente tem o lançamento dela; 3 internação não servida não gastou nada.
"""
from ledger.audit import AuditReport
from ledger.constants import Nature
from ledger.models import Entry

from .models import FED, HospitalStay


def audit_hospital() -> AuditReport:
    report = AuditReport()
    n = 0
    for s in HospitalStay.objects.iterator():
        n += 1
        if s.feeding != FED:
            if s.cost_cents or s.units or s.patient_paid_cents:
                report.add(3, "UNSERVED_STAY_SPENT", stay=s.pk)
            continue
        paid = sum(Entry.objects.filter(transaction__key=s.ledger_key, from_account_id=s.payer_account_id).values_list("amount", flat=True))
        if paid != s.cost_cents:
            report.add(1, "MEAL_PAYMENT_MISMATCH", stay=s.pk, expected=s.cost_cents, paid=paid)
        share = sum(Entry.objects.filter(transaction__key=f"hospital:{s.pk}:share", nature=Nature.TREATMENT.value).values_list("amount", flat=True))
        if share != s.patient_paid_cents:
            report.add(2, "PATIENT_SHARE_MISMATCH", stay=s.pk, expected=s.patient_paid_cents, paid=share)
    report.stats["stays"] = n
    return report
