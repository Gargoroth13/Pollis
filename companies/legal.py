"""
Valores legais que as Empresas aplicam (design/11 §11.1): a lei em vigor ou, sem lei, o padrão do próprio `11` em `params`. Toda leitura passa por
aqui; assim uma lei nova vale para todos no mesmo tick em que entra em vigor (07 §07.16), sem retroatividade.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from legislation.laws import in_force_value

from . import params


def _rate(key: str, default: Decimal) -> Decimal:
    percent = in_force_value(key, "percent", None)
    return default if percent is None else Decimal(percent) / 100


def income_tax_rate() -> Decimal:
    return _rate("income_tax", params.INCOME_TAX_RATE)


def tax_city(company_id: int):
    """09 §45.5: o imposto de vendas e o de salários pertencem à cidade onde a empresa opera. None: ninguém sabe a cidade, e o imposto não é atribuído a nenhuma."""
    from . import gates
    city = gates.city_of(company_id)
    return None if city is None else ("city", city)


def sales_tax_rate() -> Decimal:
    from contracts.params import SALES_TAX_RATE
    return _rate("sales_tax", SALES_TAX_RATE)


def minimum_wage() -> int:
    """`W`: salário mínimo por dia, em centavos."""
    return in_force_value("minimum_wage", "cents", params.MIN_WAGE_PER_DAY_CENTS)


def wage_ceiling() -> Optional[int]:
    """`T`: teto salarial por dia, em centavos; None = sem teto."""
    return in_force_value("wage_ceiling", "cents", params.WAGE_CEILING_PER_DAY_CENTS)


def max_companies_of_type() -> int:
    """Regulação antitruste: empresas do MESMO tipo por proprietário."""
    return in_force_value("antitrust", "max_companies", params.MAX_COMPANIES_OF_TYPE)
