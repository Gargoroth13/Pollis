"""
Para onde o dinheiro foi (GD 2026-12-30, 3.1 e 3.2). Só lê o registro monetário (24): cada lançamento tem UMA conta de origem e UMA de destino, então toda soma aqui fecha no centavo.

  SETOR        a que grupo a CONTA pertence: jogadores, cada tipo de empresa, União, Estados, Municípios, milícias, retenções, emissão, sumidouro.
  FINALIDADE   escolas públicas, hospitais e Exército não têm conta própria: usam a de um governo. Por isso são uma segunda leitura do MESMO lançamento (`purpose`), nunca outro setor: contá-los como
               conta somaria o dinheiro duas vezes.
  RESERVA      dinheiro separado dentro da própria conta (24 §24.7). Não é fluxo: aparece como estoque (`committed`).

`flows` devolve linhas [origem, destino, natureza, finalidade, centavos, lançamentos] por faixa de `seq` (a ordem do registro), e não por horário: dois fatos no mesmo segundo nunca caem fora das duas janelas.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from django.db.models import Count, Max, Sum

from budget.constants import Area
from companies.models import Company
from ledger.constants import AccountKind as K, HoldStatus, Nature as N
from ledger.models import Account, Entry, Hold

PLAYERS, UNION, STATES, CITIES, MILITIAS, RETENTIONS, SINK, ISSUANCE = "players", "union", "states", "municipalities", "militias", "retentions", "sink", "issuance"
GOVERNMENTS = (UNION, STATES, CITIES)
SECTOR = {K.PLAYER.value: PLAYERS, K.UNION.value: UNION, K.STATE.value: STATES, K.MUNICIPALITY.value: CITIES, K.MILITIA_BANK.value: MILITIAS, K.RETENTION.value: RETENTIONS, K.SINK.value: SINK, K.ISSUANCE.value: ISSUANCE}
KIND = {v: k for k, v in SECTOR.items()}

# natureza econômica de cada natureza do registro (24 §24.8). Lista fechada: natureza nova sem classe derruba o teste
CLASSES: Dict[str, Tuple[N, ...]] = {
    "work": (N.WAGE, N.MILITARY_PAY, N.POLITICAL_SALARY, N.PROFESSIONAL_FEE), "owner_income": (N.OWNER_SALARY, N.PROFIT_DISTRIBUTION), "tax": (N.TAX_SALES, N.TAX_INCOME, N.TAX_PROPERTY), "trade": (N.SALE,),
    "public_service": (N.TUITION, N.TREATMENT), "public_spending": (N.PUBLIC_WORKS_PAYMENT, N.SUBSIDY), "between_governments": (N.GOV_TRANSFER,), "fee": (N.TRAVEL_FEE, N.MAIL_FEE, N.PRODUCTION_CHANGE_FEE),
    "business_investment": (N.COMPANY_FOUNDING, N.COMPANY_UPGRADE), "donation_or_capital": (N.DONATION,), "rent": (N.RENT,), "compensation": (N.PENALTY, N.INDEMNITY, N.REIMBURSEMENT),
    "property_exchange": (N.AUCTION_PAYMENT, N.LOAN_PRINCIPAL, N.LOAN_REPAYMENT, N.LOAN_INTEREST, N.BOND_PURCHASE, N.BOND_INTEREST, N.BOND_REDEMPTION),
    "custody": (N.RETENTION_IN, N.RETENTION_RELEASE, N.RETENTION_REFUND), "leaves_the_game": (N.MILITIA_FOUNDING, N.MILITIA_UPGRADE, N.CAMPAIGN_COST), "issue": (N.SCENARIO_GRANT,), "correction": (N.REVERSAL,)}
CLASS_OF = {n.value: name for name, natures in CLASSES.items() for n in natures}
PATRIMONIAL = ("property_exchange", "custody", "between_governments", "donation_or_capital", "correction")            # muda de mãos sem ninguém produzir nem consumir nada

SCHOOLS, HOSPITALS, ARMY, NONE = "public_schools", "hospitals", "army", ""


def purpose_of(nature: str, category: str, reference_kind: str) -> str:
    if nature == N.MILITARY_PAY.value or category == Area.MILITARY.value or reference_kind == "soldier":
        return ARMY
    if category == Area.HEALTH.value or reference_kind == "hospital_stay":
        return HOSPITALS
    if category == Area.EDUCATION.value or reference_kind in ("course", "school_wage"):
        return SCHOOLS
    return NONE


def last_seq() -> int:
    return Entry.objects.aggregate(m=Max("seq"))["m"] or 0


def flows(after: int = 0, until: Optional[int] = None) -> List[List[Any]]:
    """Os lançamentos com `after` < seq ≤ `until`, somados por origem, destino, natureza e finalidade."""
    types = dict(Company.objects.values_list("pk", "type"))

    def sector(kind: str, owner: int) -> str:
        return f"company:{types.get(owner, 'unknown')}" if kind == K.COMPANY.value else SECTOR[kind]
    rows = Entry.objects.filter(seq__gt=after)
    if until is not None:
        rows = rows.filter(seq__lte=until)
    total: Dict[tuple, List[int]] = defaultdict(lambda: [0, 0])
    accounts = {pk: sector(kind, owner) for pk, kind, owner in Account.objects.values_list("pk", "kind", "owner_id")}
    for src, dst, nature, category, reference, cents, n in rows.order_by().values_list("from_account_id", "to_account_id", "nature", "category", "reference_kind").annotate(v=Sum("amount"), n=Count("seq")):
        cell = total[(accounts[src], accounts[dst], nature, purpose_of(nature, category, reference))]
        cell[0] += cents
        cell[1] += n
    return [[*k, *v] for k, v in sorted(total.items())]


def committed() -> Dict[str, int]:
    """Reservas ativas por tipo de conta: dinheiro que existe, mas já tem destino."""
    return {k: int(v) for k, v in Hold.objects.filter(status=HoldStatus.ACTIVE.value).order_by().values_list("account__kind").annotate(v=Sum("amount"))}


def merge(groups: Iterable[Sequence[Sequence[Any]]]) -> List[List[Any]]:
    total: Dict[tuple, List[int]] = defaultdict(lambda: [0, 0])
    for rows in groups:
        for src, dst, nature, purpose, cents, n in rows:
            total[(src, dst, nature, purpose)][0] += cents
            total[(src, dst, nature, purpose)][1] += n
    return [[*k, *v] for k, v in sorted(total.items())]


def group(sector: str) -> str:
    return "companies" if sector.startswith("company:") else sector


def matrix(rows: Sequence[Sequence[Any]], *, detailed: bool = False) -> Dict[str, Dict[str, int]]:
    """origem → destino → centavos. `detailed` separa as empresas por tipo."""
    out: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    name = (lambda s: s) if detailed else group
    for src, dst, _, _, cents, _ in rows:
        out[name(src)][name(dst)] += cents
    return {k: dict(sorted(v.items())) for k, v in sorted(out.items())}


def by_sector(rows: Sequence[Sequence[Any]], *, detailed: bool = False) -> Dict[str, Dict[str, Any]]:
    """Por setor: quanto entrou, quanto saiu, quanto ficou e de que natureza. O que circula DENTRO do setor aparece à parte (`inside`): não muda o que ele tem."""
    out: Dict[str, Dict[str, Any]] = {}
    name = (lambda s: s) if detailed else group
    for src, dst, nature, _, cents, _ in rows:
        a, b, kind = name(src), name(dst), CLASS_OF.get(nature, "unclassified")
        for s in (a, b):
            out.setdefault(s, {"in": 0, "out": 0, "kept": 0, "inside": 0, "in_by_class": defaultdict(int), "out_by_class": defaultdict(int)})
        if a == b:
            out[a]["inside"] += cents
            continue
        out[a]["out"] += cents
        out[a]["out_by_class"][kind] += cents
        out[b]["in"] += cents
        out[b]["in_by_class"][kind] += cents
    for v in out.values():
        v["kept"], v["in_by_class"], v["out_by_class"] = v["in"] - v["out"], dict(sorted(v["in_by_class"].items())), dict(sorted(v["out_by_class"].items()))
    return dict(sorted(out.items()))


def by_purpose(rows: Sequence[Sequence[Any]]) -> Dict[str, Dict[str, int]]:
    """Escolas públicas, hospitais e Exército: o que cada um pagou e recebeu pela conta do governo que o mantém."""
    out: Dict[str, Dict[str, int]] = defaultdict(lambda: {"received": 0, "paid": 0})
    for src, dst, _, purpose, cents, _ in rows:
        if purpose:
            if src in GOVERNMENTS:
                out[purpose]["paid"] += cents
            if dst in GOVERNMENTS and src not in GOVERNMENTS:
                out[purpose]["received"] += cents
    return dict(sorted(out.items()))


def periods(series: Sequence[Dict[str, Any]], days: int) -> List[Dict[str, Any]]:
    """Os fluxos das fotos agrupados em blocos de `days` dias."""
    from .assessment import day_of
    if not series:
        return []
    start, blocks = series[0]["at"], defaultdict(list)
    for shot in series[1:]:
        blocks[(max(1, day_of(shot, start)) - 1) // days].append(shot.get("flows") or [])
    return [{"from_day": b * days + 1, "to_day": (b + 1) * days, "flows": merge(g)} for b, g in sorted(blocks.items())]


def reconcile(series: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Entre cada par de fotos, para cada tipo de conta: saldo de depois − saldo de antes = o que entrou − o que saiu. Os saldos vêm das contas e os fluxos vêm dos lançamentos: são duas medidas
    independentes. `problems` lista cada janela que não fecha, com o resíduo; vazio = todo centavo tem origem e destino.
    """
    problems, moved, unclassified = [], 0, 0
    for i, (before, after) in enumerate(zip(series, series[1:])):
        if after.get("flows") is None:
            return {"measured": False, "windows": 0, "problems": [], "moved_cents": 0, "unclassified_cents": 0}
        net: Dict[str, int] = defaultdict(int)
        for src, dst, nature, _, cents, _ in after["flows"]:
            net[K.COMPANY.value if src.startswith("company:") else KIND[src]] -= cents
            net[K.COMPANY.value if dst.startswith("company:") else KIND[dst]] += cents
            moved += cents
            unclassified += cents if nature not in CLASS_OF else 0
        for kind in sorted({*net, *before["money_by_kind"], *after["money_by_kind"]}):
            residue = after["money_by_kind"].get(kind, 0) - before["money_by_kind"].get(kind, 0) - net[kind]
            if residue:
                problems.append({"window": i + 1, "at": after["at"], "kind": kind, "residue_cents": residue})
    return {"measured": True, "windows": max(0, len(series) - 1), "problems": problems, "moved_cents": moved, "unclassified_cents": unclassified}
