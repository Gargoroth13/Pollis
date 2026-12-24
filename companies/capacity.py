"""
Capacidade administrativa (design/25 §25.1): retornos decrescentes por número de funcionários, sem limite rígido de contratação.

`E = min(1, √(C/N))`, com `C` por estrela `[PROV]` e `N` = funcionários contratados (vagas OCUPADAS, sem o cargo Dono, que não é emprego
contratado, 02 §16). `N = 0` → `E = 1`. E multiplica UMA vez a entrega de cada Trabalhar da atividade-fim: unidades produzidas (Matriz e
Industrial), capacidade de venda (Varejo) e progresso da obra (Construtora). Não se aplica ao bônus do Engenheiro nem ao efeito do Advogado:
o bônus já multiplica a atividade-fim e aplicar E nos dois contaria a perda duas vezes. Nunca reduz remuneração, teto de qualidade ou estoque.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from core.breakdown import Calc, Explained

from . import params
from .constants import PositionKind, PositionStatus
from .models import Company, Position

_Q = Decimal("0.000001")


def employees_of(company_id: int) -> int:
    return (Position.objects.filter(company_id=company_id, status=PositionStatus.FILLED.value)
            .exclude(kind=PositionKind.OWNER.value).count())


def efficiency_for(capacity: int, employees: int) -> Decimal:
    """Função pura: `min(1, √(C/N))`, arredondada a 6 casas (determinística em qualquer plataforma)."""
    if employees <= capacity:
        return Decimal(1)
    return (Decimal(capacity) / Decimal(employees)).sqrt().quantize(_Q)


def efficiency_of(company_id: int, at: Optional[int] = None) -> Explained:
    stars = Company.objects.values_list("stars", flat=True).get(pk=company_id)
    capacity, employees = params.ADMIN_CAPACITY_PER_STAR[stars], employees_of(company_id)
    detail = Calc("administrative_capacity", capacity).add("employees_over_capacity", -max(0, employees - capacity)).result(at)
    return Calc("neutral", 1).mul("administrative_efficiency", efficiency_for(capacity, employees), detail=detail).result(at)
