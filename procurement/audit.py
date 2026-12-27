"""Auditoria do estoque público: 1 cada saldo é a soma dos movimentos; 2 toda entrada por contrato vem de uma ocorrência cumprida; 3 o que saiu para uma escola entrou nela; 4 contrato encerrado não reserva nada."""
from django.db.models import Sum

from contracts.models import Contract
from ledger.audit import AuditReport
from ledger.models import Hold
from schools.models import MaterialMovement

from .constants import PublicStockOperation
from .models import PublicStock, PublicStockMovement


def audit_procurement() -> AuditReport:
    report = AuditReport()
    for s in PublicStock.objects.all():
        total = PublicStockMovement.objects.filter(account_id=s.account_id, product_id=s.product_id).aggregate(t=Sum("delta"))["t"] or 0
        value = PublicStockMovement.objects.filter(account_id=s.account_id, product_id=s.product_id).aggregate(t=Sum("value_cents"))["t"] or 0
        if value != s.value_cents or s.value_cents < 0 or (s.quantity == 0 and s.value_cents):
            report.add(1, "PUBLIC_STOCK_VALUE_MISMATCH", stock=s.pk, recorded=s.value_cents, expected=value)
        if total != s.quantity:
            report.add(1, "PUBLIC_STOCK_MISMATCH", stock=s.pk, recorded=s.quantity, expected=total)
    n, running = 0, {}
    for m in PublicStockMovement.objects.order_by("id").iterator():
        n += 1
        running[(m.account_id, m.product_id)] = running.get((m.account_id, m.product_id), 0) + m.delta
        if running[(m.account_id, m.product_id)] != m.quantity_after:
            report.add(1, "PUBLIC_STOCK_CHAIN_BROKEN", movement=m.pk)
        if m.operation == PublicStockOperation.CONTRACT.value:
            _, contract, _, sequence, _ = m.key.split(":")
            c = Contract.objects.filter(pk=contract, type="government", executions__sequence=sequence, executions__status="success").first()
            if c is None or c.party_b_id != m.account_id or m.delta != c.terms["quantity"]:
                report.add(2, "PUBLIC_DELIVERY_WITHOUT_EXECUTION", movement=m.pk)
        elif m.operation == PublicStockOperation.TO_SCHOOL.value and not MaterialMovement.objects.filter(key=m.key, delta=-m.delta).exists():
            report.add(3, "PUBLIC_STOCK_LOST", movement=m.pk)
    for c in Contract.objects.filter(type="government", activated_at__isnull=False):
        h = Hold.objects.filter(key=f"contract:{c.pk}:budget").first()
        left = c.terms["quantity"] * c.terms["unit_price_cents"] * c.occurrences - sum(c.terms["quantity"] * c.terms["unit_price_cents"] for _ in c.executions.filter(status="success"))
        running = c.status in ("active", "defaulted")
        if h is None or (h.status == "active") != (running and left > 0) or (running and not (h.amount == left or (h.account.kind == "union" and h.amount >= left))):
            report.add(4, "CONTRACT_RESERVE_MISMATCH", contract=c.pk, status=c.status)
    report.stats["public_stock_movements"] = n
    return report
