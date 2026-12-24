"""
Auditoria da falência (design/25 §25.5-25.7). Só LÊ. Invariantes (numeração própria deste app):
  1  empresa e falência coerentes: em liquidação ⇔ falência aberta; arquivada ⇔ falência concluída; nenhuma falida tem funcionário, vaga ou contrato em vigor
  2  o decreto respeita o prazo de inadimplência; a liquidação não passa do prazo (além do próprio tick de encerramento)
  3  ativo vendido: pagamento `SALE` do arrematante à empresa pelo lance vencedor; lances crescentes, acima do mínimo da fase, nunca do antigo Dono
  4  ativo não vendido: foi ao poder público (título do Município ou movimento do estoque da União); o estoque da União é a soma dos movimentos
  5  concluída: sem ativo em leilão, sem estoque, sem imóvel, sem dívida aberta e com a conta zerada; perdas = soma das obrigações encerradas
"""
from __future__ import annotations

from collections import defaultdict

from django.db.models import Q

from companies import params as company_params
from companies.constants import CompanyStatus, PositionKind, PositionStatus
from companies.models import Company, Position, StockItem
from contracts.models import Contract
from ledger.audit import AuditReport
from ledger.constants import AccountKind, Nature, ObligationStatus
from ledger.models import Account, Entry, Obligation
from properties.constants import OwnerKind
from properties.models import LotTitle, TitleEvent

from . import params
from .constants import REFERENCE_KIND, AssetKind, BankruptcyStatus, LotStatus
from .models import Bankruptcy, CreditorLoss, LiquidationLot, PublicStockItem, PublicStockMovement


def audit_insolvency() -> AuditReport:
    report = AuditReport()
    rows = {b.company_id: b for b in Bankruptcy.objects.all()}
    for company in Company.objects.order_by("id").iterator():
        b = rows.get(company.pk)
        expected = (CompanyStatus.OPERATING if b is None else
                    CompanyStatus.LIQUIDATING if b.status == BankruptcyStatus.LIQUIDATING.value else CompanyStatus.ARCHIVED)
        if company.status != expected.value:
            report.add(1, "COMPANY_STATUS_MISMATCH", company=company.pk, status=company.status, expected=expected.value)
    for b in rows.values():
        _one(report, b)
    totals = defaultdict(int)
    for m in PublicStockMovement.objects.order_by("id").iterator():
        totals[m.product_id] += m.delta
        if totals[m.product_id] != m.quantity_after:
            report.add(4, "PUBLIC_STOCK_CHAIN_BROKEN", movement=m.pk)
    if {p.product_id: p.quantity for p in PublicStockItem.objects.all() if p.quantity} != {k: v for k, v in totals.items() if v}:
        report.add(4, "PUBLIC_STOCK_MISMATCH")
    report.stats.update({"bankruptcies": len(rows), "lots": LiquidationLot.objects.count()})
    return report


def _one(report: AuditReport, b: Bankruptcy) -> None:
    if Position.objects.filter(company_id=b.company_id).exclude(kind=PositionKind.OWNER.value).exclude(status=PositionStatus.CLOSED.value).exists():
        report.add(1, "BANKRUPT_WITH_STAFF", company=b.company_id)
    if Contract.objects.filter(Q(party_a_kind="company", party_a_id=b.company_id) | Q(party_b_kind="company", party_b_id=b.company_id)) \
            .filter(status__in=("proposed", "active", "defaulted")).exists():
        report.add(1, "BANKRUPT_WITH_CONTRACT", company=b.company_id)
    if b.decreed_at - b.default_since < company_params.BANKRUPTCY_AFTER_SECONDS:
        report.add(2, "DECREED_TOO_EARLY", company=b.company_id)
    if b.closed_at is not None and b.closed_at > b.deadline_at + params.DAY:
        report.add(2, "LIQUIDATION_AFTER_DEADLINE", company=b.company_id, closed_at=b.closed_at, deadline=b.deadline_at)
    account = Account.objects.get(kind=AccountKind.COMPANY.value, owner_id=b.company_id)
    for lot in b.lots.order_by("id"):
        previous = {}
        for bid in lot.bid_rows.order_by("sequence"):
            minimum = max(1, -(-lot.reference_cents * params.TRANCHES[bid.tranche][1] // 100))
            if bid.amount_cents < max(minimum, previous.get(bid.tranche, 0) + 1):
                report.add(3, "LIQUIDATION_BID_TOO_LOW", lot=lot.pk, sequence=bid.sequence, amount=bid.amount_cents)
            if bid.acted_by == b.owner_id:
                report.add(3, "FORMER_OWNER_BID", lot=lot.pk, sequence=bid.sequence)
            previous[bid.tranche] = bid.amount_cents
        if lot.status == LotStatus.SOLD.value:
            gross = sum(Entry.objects.filter(transaction__key=lot.ledger_key).values_list("amount", flat=True))
            entry = Entry.objects.filter(transaction__key=lot.ledger_key, nature=Nature.SALE.value, to_account=account).first()
            if entry is None or gross != lot.top_bid_cents:
                report.add(3, "LIQUIDATION_PAYMENT_MISMATCH", lot=lot.pk, paid=gross, bid=lot.top_bid_cents)
        elif lot.status == LotStatus.PUBLIC.value:
            moved = (TitleEvent.objects.filter(lot_id=lot.land_id, reason="public_transfer", reference_id=str(lot.pk)).exists()
                     if lot.kind == AssetKind.PROPERTY.value else
                     PublicStockMovement.objects.filter(key=f"{REFERENCE_KIND}:{lot.pk}:public", delta=lot.quantity).exists())
            if not moved:
                report.add(4, "UNSOLD_ASSET_LOST", lot=lot.pk)
    losses = sum(CreditorLoss.objects.filter(bankruptcy=b).values_list("amount", flat=True))
    if losses != b.losses:
        report.add(5, "LOSSES_MISMATCH", company=b.company_id, recorded=b.losses, found=losses)
    if b.status == BankruptcyStatus.CLOSED.value:
        leftovers = {"stock": StockItem.objects.filter(company_id=b.company_id, quantity__gt=0).exists(),
                     "land": LotTitle.objects.filter(owner_kind=OwnerKind.COMPANY.value, owner_id=b.company_id).exists(),
                     "debt": Obligation.objects.filter(debtor=account, status=ObligationStatus.OPEN.value).exists(),
                     "cash": account.balance != 0, "auction": b.lots.filter(status=LotStatus.OPEN.value).exists()}
        if any(leftovers.values()):
            report.add(5, "CLOSED_WITH_LEFTOVERS", company=b.company_id, **leftovers)
