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
from .constants import CompanyType, PositionKind, PositionStatus
from .models import Company, Position

_Q = Decimal("0.000001")


def employees_of(company_id: int) -> int:
    return (Position.objects.filter(company_id=company_id, status=PositionStatus.FILLED.value)
            .exclude(kind=PositionKind.OWNER.value).count())


def _with_diplomas_and_staff(calc: Calc, company_id: int, kind: str, base: int, at: Optional[int]) -> Calc:
    """GD 2026-12-27 (4.5): o Dono formado em Administração (ou em Economia, na Financeira) administra mais gente; Administradores e Economistas somam pelo que trabalharam hoje."""
    from core import clock as game_clock
    from ledger.money import competence_day_of
    from . import support
    from .delegation import diplomas
    from .services import owner_of
    held, day = diplomas(owner_of(company_id)), competence_day_of(game_clock.now() if at is None else at)
    if "administration" in held:
        calc.add("owner_administration_diploma", base * params.OWNER_DIPLOMA_CAPACITY)
    if kind == CompanyType.FINANCIAL.value and "economics" in held:
        calc.add("owner_economics_diploma", base * params.OWNER_DIPLOMA_CAPACITY)
    for role in (PositionKind.ADMINISTRATOR, PositionKind.ECONOMIST):
        total = support.daily_total(company_id, role.value, day)["total"]
        if total:
            calc.add(f"{role.value}_works_today", total)
    return calc


def efficiency_for(capacity, employees: int) -> Decimal:
    """Função pura: `min(1, √(C/N))`, arredondada a 6 casas (determinística em qualquer plataforma)."""
    if employees <= capacity:
        return Decimal(1)
    return (Decimal(capacity) / Decimal(employees)).sqrt().quantize(_Q)


def efficiency_of(company_id: int, at: Optional[int] = None) -> Explained:
    stars, kind = Company.objects.values_list("stars", "type").get(pk=company_id)
    base, employees = params.ADMIN_CAPACITY_PER_STAR[stars], employees_of(company_id)
    calc = Calc("administrative_capacity", base)
    if employees > base:                                       # só importa quando falta capacidade: o resto da conta é poupado
        calc = _with_diplomas_and_staff(calc, company_id, kind, base, at)
    capacity = calc.value
    detail = calc.add("employees_over_capacity", -max(Decimal(0), employees - capacity)).result(at)
    return Calc("neutral", 1).mul("administrative_efficiency", efficiency_for(capacity, employees), detail=detail).result(at)
