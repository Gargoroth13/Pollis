"""
Subsídio setorial (11 §11.1: "o governo paga parte do valor de produtos ou categorias selecionadas", 0% a 75%, padrão 0%; 09 §29).

Uma lei federal por categoria de produto. Vale na compra de um jogador no Varejo: a União transfere a parte dela ao comprador na mesma transação, antes do pagamento; a loja vende pelo preço
anunciado, com o imposto de sempre, e a referência de preço do produto não muda. Limites, para que a lei não vire uma torneira:
  - incide sobre o menor entre o preço pago e o preço de referência (subir o preço não aumenta o subsídio além dela);
  - não vale entre partes relacionadas (o Dono que compra da própria loja);
  - é gasto que pode esperar: sem caixa livre na União, ou com ela inadimplente, o comprador paga o preço cheio. Nunca vira dívida.
"""
from __future__ import annotations

from decimal import ROUND_FLOOR, Decimal
from typing import Optional

from budget import debt
from budget.constants import Area, Level
from companies.related import related
from core.breakdown import Calc, Explained
from ledger import services as ledger
from ledger.constants import Nature
from legislation.laws import in_force_value

from . import pricing

LAW = "sector_subsidy"
CATEGORIES = ("food", "material", "equipment", "durable")               # o militar não vai ao Varejo


def percent_of(product) -> Decimal:
    return Decimal(in_force_value(f"{LAW}:{product.category}", "percent", 0)) if product.category in CATEGORIES else Decimal(0)


def quote(product, quantity: int, unit_price_cents: int, buyer_id: int, seller_company: int) -> Optional[Explained]:
    """Quanto a União paga desta compra, com a conta; None quando não há subsídio."""
    share = percent_of(product)
    if share <= 0 or related(("player", buyer_id), ("company", seller_company)) or debt.discretionary_refusal(Level.UNION, 0) is not None:
        return None
    ref = pricing.reference_of(product)
    base = Decimal(unit_price_cents) if ref is None else min(Decimal(unit_price_cents), ref)
    calc = Calc("subsidised_unit_price", base).mul("quantity", quantity).mul("subsidy_law", share / 100)
    calc.add("round", calc.value.to_integral_value(rounding=ROUND_FLOOR) - calc.value).cap("union_free_cash", max(0, ledger.available_of(ledger.union_account().pk)))
    out = calc.result()
    return out if out.value > 0 else None


def grant(found: Explained, buyer_id: int, key: str, reference: tuple, now: int):
    return ledger.transfer(ledger.union_account().pk, ledger.player_account(buyer_id).pk, int(found.value), Nature.SUBSIDY, key=f"{key}:subsidy", reference_kind=reference[0], reference_id=reference[1], at=now,
                           category=Area.SOCIAL_PROGRAMS.value, operation="sector_subsidy", explained=found.to_dict())
