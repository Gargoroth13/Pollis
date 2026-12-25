"""
Auditoria das obras públicas (09 §14-15): 1 obra ativa tem exatamente o preço reservado na conta do governo, e obra encerrada não reserva nada; 2 obra concluída foi paga uma vez, pelo preço
publicado, do governo à Construtora, e o prédio existe e é público; 3 obra não concluída não pagou nada; 4 o preço não passa do teto.
"""
from budget.constants import Level
from budget.govs import account_of
from ledger.audit import AuditReport
from ledger.constants import Nature
from ledger.models import Entry
from properties.models import Building

from .constants import WorkStatus
from .models import PublicWork


def audit_works() -> AuditReport:
    report = AuditReport()
    n = 0
    for w in PublicWork.objects.select_related("hold").iterator():
        n += 1
        active = w.status in (WorkStatus.OPEN.value, WorkStatus.BUILDING.value)
        if w.hold is None or (w.hold.status == "active") != active or (active and w.hold.amount != w.price_cents) or w.hold.account_id != account_of(Level(w.level), w.territory).pk:
            report.add(1, "WORK_RESERVE_MISMATCH", work=w.pk, status=w.status)
        paid = list(Entry.objects.filter(reference_kind="public_work", reference_id=str(w.pk), nature=Nature.PUBLIC_WORKS_PAYMENT.value).values_list("amount", "to_account__owner_id"))
        if w.status == WorkStatus.COMPLETED.value:
            if paid != [(w.price_cents, w.company_id)]:
                report.add(2, "WORK_PAYMENT_MISMATCH", work=w.pk, paid=paid)
            if not Building.objects.filter(lot_id=w.lot_id, job_id=w.job_id, kind=w.kind).exists():
                report.add(2, "WORK_WITHOUT_BUILDING", work=w.pk)
        elif paid:
            report.add(3, "UNFINISHED_WORK_PAID", work=w.pk)
        if w.price_cents > w.ceiling_cents:
            report.add(4, "WORK_ABOVE_CEILING", work=w.pk)
    report.stats["works"] = n
    return report
