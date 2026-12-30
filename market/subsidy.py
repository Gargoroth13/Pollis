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
from core.readscope import memo
from ledger import services as ledger
from ledger.constants import Nature
from legislation.laws import in_force_value

from . import pricing

LAW = "sector_subsidy"
CATEGORIES = ("food", "material", "equipment", "durable")               # o militar não vai ao Varejo


@memo
def _share(category: str) -> Decimal:
    return Decimal(in_force_value(f"{LAW}:{category}", "percent", 0))


def percent_of(product) -> Decimal:
    return _share(product.category) if product.category in CATEGORIES else Decimal(0)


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


def _unit_help(product, unit_price_cents: int, share: Decimal, ref: Optional[Decimal], quantity: int, free: int) -> int:
    base = Decimal(unit_price_cents) if ref is None else min(Decimal(unit_price_cents), ref)
    return min(int((base * quantity * share / 100).to_integral_value(rounding=ROUND_FLOOR)), free)


def _terms(product):
    """(porcentagem, referência, caixa livre da União) quando há subsídio em vigor para o produto; None quando não há. Não olha quem compra nem de quem."""
    share = percent_of(product)
    if share <= 0 or debt.discretionary_refusal(Level.UNION, 0) is not None:
        return None
    free = max(0, ledger.available_of(ledger.union_account().pk))
    return (share, pricing.reference_of(product), free) if free else None


def announced_limit(product, money_cents: int) -> int:
    """
    O maior preço ANUNCIADO que alguém com este dinheiro consegue pagar por UMA unidade, contando o subsídio: com R$ 12 e 50%, um produto de R$ 20 custa R$ 10 e cabe. É com isto que se filtra uma
    pesquisa pelo bolso; filtrar pelo preço cheio escondia justamente de quem tem pouco o que o subsídio põe ao alcance dele.
    """
    terms = _terms(product)
    if terms is None or money_cents < 0:
        return money_cents
    share, ref, free = terms
    low, high = money_cents, money_cents * 100 // max(1, 100 - int(share)) + 1 if ref is None else money_cents + _unit_help(product, int(ref) + 1, share, ref, 1, free)
    if ref is None:
        high = min(high, money_cents + free)
    while low < high:                                    # o preço líquido nunca cai quando o anunciado sobe: busca binária
        middle = (low + high + 1) // 2
        if middle - _unit_help(product, middle, share, ref, 1, free) <= money_cents:
            low = middle
        else:
            high = middle - 1
    return low


def net_unit(product, unit_price_cents: int) -> int:
    """O que UMA unidade custa a um comprador qualquer, sem parte relacionada: o número que a pesquisa mostra e compara."""
    terms = _terms(product)
    return unit_price_cents if terms is None else unit_price_cents - _unit_help(product, unit_price_cents, *terms[:2], 1, terms[2])


def net_total(product, quantity: int, unit_price_cents: int, buyer_id: int, seller_company: int) -> int:
    """Quanto sai do bolso do comprador, pela MESMA conta da compra."""
    found = quote(product, quantity, unit_price_cents, buyer_id, seller_company)
    return quantity * unit_price_cents - (0 if found is None else int(found.value))


def affordable_units(product, unit_price_cents: int, buyer_id: int, seller_company: int, money_cents: int, most: int) -> int:
    """Quantas unidades (até `most`) cabem no dinheiro, contando o subsídio e o caixa da União, que pode acabar no meio da compra."""
    low, high = 0, max(0, most)
    while low < high:
        middle = (low + high + 1) // 2
        if net_total(product, middle, unit_price_cents, buyer_id, seller_company) <= money_cents:
            low = middle
        else:
            high = middle - 1
    return low


def grant(found: Explained, buyer_id: int, key: str, reference: tuple, now: int):
    return ledger.transfer(ledger.union_account().pk, ledger.player_account(buyer_id).pk, int(found.value), Nature.SUBSIDY, key=f"{key}:subsidy", reference_kind=reference[0], reference_id=reference[1], at=now,
                           category=Area.SOCIAL_PROGRAMS.value, operation="sector_subsidy", explained=found.to_dict())
