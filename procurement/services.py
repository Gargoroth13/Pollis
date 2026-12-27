"""
Compras públicas de produtos: o tipo de contrato `government` (18 §18.2, §18.14 Fluxo B; 09 §17; 19 §19.6, §19.11).

É o contrato de FORNECIMENTO do motor de Contratos com o governo como comprador; muda só o que é do governo:
  o que se compra   só o que tem uso definido para aquele nível (`params.BUYS`)
  preço             até o teto objetivo: referência de mercado entre partes não relacionadas (ou o preço-base) × (1 + margem limitada, 10 §19)
  dinheiro          o valor inteiro fica reservado na conta do governo quando o contrato entra em vigor, dentro da dotação da área e do teto de déficit; o que não for usado volta
  multa             até a mesma margem do valor do contrato: uma multa enorme seria um jeito de tirar dinheiro do governo sem entregar nada
  destino           estoque público do governo; dali o Prefeito ou o Diretor leva os Materiais escolares a uma escola
  conflito          empresa de quem ocupa cargo político não recebe contrato público (06.23)
"""
from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any, Dict, List, Optional

from django.db import transaction

from budget import fiscal, plans
from budget.authority import authority_refusal
from budget.constants import Level
from budget.govs import account_of, gov_of
from catalog import services as catalog
from catalog.models import Product
from companies import legal, stock
from companies.services import owner_of
from contracts import handlers, schedule
from contracts.constants import REFERENCE_KIND, ContractType, Frequency, PartyKind, Responsible
from core import clock as game_clock
from core.breakdown import Calc, Explained
from ledger import services as ledger
from ledger.models import Hold
from ledger.money import percent_of
from ledger.services import HoldUse
from market.reference import valid_reference
from players.models import Player
from players.services import ActionResult
from politics import rules as politics
from schools import materials, staff
from schools.constants import MATERIALS_PRODUCT, SchoolKind
from schools.models import School
from works.params import MARGIN

from .constants import PublicStockOperation
from .models import PublicStock, PublicStockMovement
from .params import BUYS, HOSPITAL_FOODS


def refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


# --- estoque público ------------------------------------------------------------------------------------------------------------------------

def stock_of(account_id: int, product_key: str) -> int:
    return PublicStock.objects.filter(account_id=account_id, product__key=product_key).values_list("quantity", flat=True).first() or 0


def move_stock(account_id: int, product_key: str, delta: int, operation: PublicStockOperation, *, key: str, reference_kind: str, reference_id, at: Optional[int] = None,
               quality: Optional[Decimal] = None, value_cents: Optional[int] = None) -> ActionResult:
    """Toda entrada e saída do estoque público. Idempotente por `key`; não fica negativo. `value_cents`: o que a entrada custou; a saída leva o custo médio (a última unidade leva o resto)."""
    with transaction.atomic():
        done = PublicStockMovement.objects.filter(key=key).first()
        if done is not None:
            return ActionResult(True, "OK", {"already_applied": True, "quantity": done.quantity_after, "value_cents": -done.value_cents})
        PublicStock.objects.get_or_create(account_id=account_id, product=Product.objects.get(key=product_key))
        row = PublicStock.objects.select_for_update().get(account_id=account_id, product__key=product_key)
        if delta == 0 or row.quantity + delta < 0:
            return refuse("INSUFFICIENT_PUBLIC_STOCK", have=row.quantity, required=-delta)
        if delta > 0:
            row.quality = stock._blend(row.quantity, row.quality, delta, quality)
        value = (value_cents or 0) if delta > 0 else -(row.value_cents if row.quantity + delta == 0 else row.value_cents * -delta // row.quantity)
        row.quantity += delta
        row.value_cents += value
        row.save(update_fields=["quantity", "quality", "value_cents"])
        PublicStockMovement.objects.create(account_id=account_id, product_id=row.product_id, delta=delta, quantity_after=row.quantity, value_cents=value, operation=operation.value, key=key, reference_kind=reference_kind,
                                           reference_id=str(reference_id), at=game_clock.now() if at is None else at)
        return ActionResult(True, "OK", {"quantity": row.quantity, "value_cents": -value})


def grant_stock(level: Level, territory: int, product_key: str, quantity: int, *, scenario: str) -> ActionResult:
    """Dotação explícita do cenário (19 §19.46): só produtos que aquele nível pode ter."""
    if not scenario or product_key not in BUYS[level] or not isinstance(quantity, int) or quantity <= 0:
        return refuse("INVALID_PARAMS")
    account = account_of(level, territory)
    return move_stock(account.pk, product_key, quantity, PublicStockOperation.SCENARIO, key=f"scenario:{scenario}:{account.pk}:{product_key}", reference_kind="scenario", reference_id=scenario)


# --- o contrato -----------------------------------------------------------------------------------------------------------------------------------

def price_ceiling(product_key: str, now: Optional[int] = None) -> Explained:
    """Centavos por unidade: o preço que o mercado pratica entre partes não relacionadas, ou o preço-base, mais a margem limitada."""
    product = catalog.get_product(product_key)
    market, _ = valid_reference(Product.objects.get(key=product_key).pk, game_clock.now() if now is None else now)
    calc = Calc("market_reference", market) if market is not None else Calc("base_price", Decimal(product.base_price) * 100)
    calc = calc.mul("limited_margin", 1 + MARGIN)
    return calc.add("round", calc.value.to_integral_value(rounding=ROUND_HALF_EVEN) - calc.value).result()


def _hold_key(contract_id: int) -> str:
    return f"contract:{contract_id}:budget"


class GovernmentSupplyHandler(handlers.SupplyHandler):
    type = ContractType.GOVERNMENT
    role_a, role_b = "seller", "buyer"
    kinds_a, kinds_b = frozenset({PartyKind.COMPANY}), frozenset({PartyKind.GOVERNMENT})
    RESPONSIBILITY = {**{k: v for k, v in handlers.SupplyHandler.RESPONSIBILITY.items() if k in ("INSUFFICIENT_STOCK", "INSUFFICIENT_FUNDS")}, "PUBLIC_STORAGE_FULL": Responsible.B}

    def buyer_refusal(self, buyer, product):
        level, _ = gov_of(buyer[1])
        return None if product in BUYS[level] else refuse("NO_VALID_USE", product=product, government=level.value, allowed=sorted(BUYS[level]))

    def prepare(self, p, today, a, b):
        done = super().prepare(p, today, a, b)
        if isinstance(done, ActionResult):
            return done
        t = done.terms
        refusal = self._public_refusal(a[1], b[1], t["product"], t["unit_price_cents"], t["quantity"] * t["unit_price_cents"], done.starts_on, p["frequency"], done.occurrences)
        if refusal is not None:
            return refusal
        done.penalty_limit = int(done.penalty_limit * MARGIN)
        return done

    def _public_refusal(self, company_id, account_id, product, price, per_delivery, starts_on, frequency, n) -> Optional[ActionResult]:
        owner = owner_of(company_id)
        if owner is not None and politics.mandate_of(owner) is not None:
            return refuse("CONFLICT_OF_INTEREST", why="empresa de quem ocupa cargo político não recebe contrato público (06.23)")
        now = game_clock.now()
        ceiling = price_ceiling(product, now)
        if price > ceiling.value:
            return refuse("PRICE_ABOVE_CEILING", ceiling=int(ceiling.value), explained=ceiling.to_dict())
        total, available = per_delivery * n, ledger.available_of(account_id)
        if available < total:
            return refuse("INSUFFICIENT_FUNDS", required=total, available=available)
        level, territory = gov_of(account_id)
        if level is Level.MUNICIPALITY:
            room = plans.area_headroom(territory, BUYS[level][product], now)
            if room is not None and room < total:
                return refuse("AREA_BUDGET_EXCEEDED", area=BUYS[level][product].value, available=room, required=total)
        deficit = fiscal.deficit_check(level, territory, [(schedule.shift(starts_on, frequency, i), per_delivery) for i in range(n)], now)
        return None if deficit.allowed else refuse("DEFICIT_CEILING", **deficit.to_dict())

    def acceptance_refusal(self, contract, today):
        t = contract.terms
        return super().acceptance_refusal(contract, today) or self._public_refusal(contract.party_a_id, contract.party_b_id, t["product"], t["unit_price_cents"], t["quantity"] * t["unit_price_cents"],
                                                                                    contract.starts_on, Frequency(contract.frequency), contract.occurrences)

    def activate(self, contract, at):
        held = ledger.hold(contract.party_b_id, self.contract_value(contract), key=_hold_key(contract.pk), reference_kind=REFERENCE_KIND, reference_id=contract.pk, at=at)
        return ActionResult(True, "OK", {"reserved_cents": self.contract_value(contract), "hold": held.detail["hold_id"]}) if held.ok else refuse(held.code, **held.detail)

    def _hold(self, contract) -> Hold:
        return Hold.objects.get(key=_hold_key(contract.pk))

    def spendable(self, contract, account_id):
        h = self._hold(contract)
        return h.amount if h.status == "active" else 0

    def payment_options(self, contract, gross):
        level, _ = gov_of(contract.party_b_id)
        # A União não paga imposto a si mesma (24, R2): da reserva sai só o que de fato sai da conta; o resto volta quando o contrato acaba.
        out = gross - percent_of(gross, legal.sales_tax_rate()) if level is Level.UNION else gross
        return {"uses": (HoldUse(self._hold(contract).pk, out),), "category": BUYS[level][contract.terms["product"]].value}

    def receive(self, contract, product, qty, *, key, quality, at, explained):
        full = self._storage_refusal(contract.party_b_id, product, qty)
        return full or move_stock(contract.party_b_id, product, qty, PublicStockOperation.CONTRACT, key=key, reference_kind=REFERENCE_KIND, reference_id=contract.pk, at=at, quality=quality,
                                  value_cents=qty * contract.terms["unit_price_cents"])

    @staticmethod
    def _storage_refusal(account_id, product, qty) -> Optional[ActionResult]:
        """Comida do hospital cabe no que a cidade consegue guardar (3.4)."""
        if product not in HOSPITAL_FOODS:
            return None
        from hospital import policy
        level, territory = gov_of(account_id)
        free = int(policy.storage_capacity(territory).value) - policy.stored_units(territory)
        return None if qty <= free else refuse("PUBLIC_STORAGE_FULL", free=max(0, free), required=qty)

    def on_ended(self, contract, at, status):
        h = self._hold(contract)
        return {"released_cents": ledger.release_hold(h.pk, at=at).detail["released"]} if h.status == "active" else {}

    def audit_success(self, report, c, e, key):
        from companies.models import StockMovement
        from market.models import MarketTransaction
        from market.recording import find_payment
        t, gross = c.terms, c.terms["quantity"] * c.terms["unit_price_cents"]
        if find_payment(key, c.party_b_id, handlers.account_of(PartyKind.COMPANY, c.party_a_id), gross, include_reversed=True) is None:
            report.add(3, "GOVERNMENT_PAYMENT_MISMATCH", contract=c.pk, sequence=e.sequence)
        out, inc = StockMovement.objects.filter(key=f"{key}:out").first(), PublicStockMovement.objects.filter(key=f"{key}:in").first()
        if out is None or inc is None or (out.delta, inc.delta, inc.account_id, inc.product.key) != (-t["quantity"], t["quantity"], c.party_b_id, t["product"]):
            report.add(3, "GOVERNMENT_DELIVERY_MISMATCH", contract=c.pk, sequence=e.sequence)
        if not MarketTransaction.objects.filter(ledger_key=key, channel="contract", buyer_kind="government").exists():
            report.add(3, "GOVERNMENT_PURCHASE_NOT_RECORDED", contract=c.pk, sequence=e.sequence)


# --- do estoque à escola ---------------------------------------------------------------------------------------------------------------------------------

def supply_school_refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != {"school", "quantity"} or any(not isinstance(v, int) or isinstance(v, bool) or not 0 < v < 2 ** 63 for v in target.values()):
        return refuse("INVALID_PARAMS")
    school = School.objects.select_related("neighborhood").filter(pk=target["school"], kind=SchoolKind.PUBLIC.value).first()
    if school is None:
        return refuse("SCHOOL_NOT_FOUND", school=target["school"])
    city = school.neighborhood.city_id
    refusal = authority_refusal(actor_id, Level.MUNICIPALITY, city, essential=True)
    if refusal is not None and staff.director_of(school.pk) != actor_id:
        return refusal
    have = stock_of(account_of(Level.MUNICIPALITY, city).pk, MATERIALS_PRODUCT)
    if have < target["quantity"]:
        return refuse("INSUFFICIENT_PUBLIC_STOCK", have=have, required=target["quantity"])
    free = materials.max_materials(school.stars) - school.materials
    return None if target["quantity"] <= free else refuse("MATERIALS_FULL", free=free)


def supply_school(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=actor_id))
        if isinstance(target, dict) and isinstance(target.get("school"), int):
            list(School.objects.select_for_update().filter(pk=target["school"]))
        refusal = supply_school_refusal(actor_id, target)
        if refusal is not None:
            return refusal
        now, city = game_clock.now(), School.objects.get(pk=target["school"]).neighborhood.city_id
        account = account_of(Level.MUNICIPALITY, city)
        key = f"to_school:{target['school']}:{PublicStockMovement.objects.filter(operation=PublicStockOperation.TO_SCHOOL.value, reference_id=str(target['school'])).count() + 1}"
        out = move_stock(account.pk, MATERIALS_PRODUCT, -target["quantity"], PublicStockOperation.TO_SCHOOL, key=key, reference_kind="school", reference_id=target["school"], at=now)
        inc = materials.credit_materials(target["school"], target["quantity"], key=key, reference_kind="public_stock", reference_id=target["school"], origin=f"government:{account.pk}", at=now) if out.ok else out
        if not inc.ok:
            transaction.set_rollback(True)
            return inc
        return ActionResult(True, "OK", {"school": target["school"], "quantity": target["quantity"], "materials": inc.detail["materials"], "left": out.detail["quantity"]})


def holdings() -> List[Dict[str, Any]]:
    """Estoque público, visível a todos (09 §33). O inventário das milícias usa a mesma trilha e é privado: não entra."""
    out = []
    for r in PublicStock.objects.select_related("product", "account").filter(quantity__gt=0).exclude(account__kind="militia_bank").order_by("account_id", "product__key"):
        level, territory = gov_of(r.account_id)
        out.append({"level": level.value, "territory": territory, "product": r.product.name, "quantity": r.quantity})
    return out


def register() -> None:
    handlers.register_type(GovernmentSupplyHandler())
