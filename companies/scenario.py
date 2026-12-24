"""
Empresas ESTABELECIDAS de um cenário inicial (D-20, decisão do GD de 2026-12-24). É ferramenta do cenário, nunca ação de jogador.

A empresa nasce como qualquer outra (tipo, estrela inicial, cargo Dono ocupado por uma conta real) com duas dotações explícitas e auditáveis: o capital, pela linha do papel no cenário
monetário (`<tipo>_company`), e o estoque inicial, por movimentos `scenario`. A fundação não é cobrada porque já aconteceu antes do dia zero: `founding_key` diz de qual cenário ela veio.
Depois do dia zero não há regra especial: salários, impostos, vendas, insolvência e falência são os de todos.
"""
from __future__ import annotations

from typing import Any, Dict

from django.db import transaction

from catalog import services as catalog
from core import clock as game_clock
from ledger import services as ledger
from ledger.constants import AccountKind
from players.models import Player
from players.services import ActionResult

from . import params, services, stock
from .constants import CompanyType, PositionKind, StockOperation
from .models import Company, Position


class _Undo(Exception):
    def __init__(self, result: ActionResult):
        self.result = result


def establish_company(player_id: int, company_type: str, name: str, *, scenario: str, stock_units: Dict[str, int], owner_salary: int = 0) -> ActionResult:
    """Recusas: SCENARIO_NOT_ACTIVE, PLAYER_NOT_FOUND, INVALID_COMPANY_TYPE, ANTITRUST_LIMIT, UNKNOWN_PRODUCT, STOCK_FULL, SCENARIO_GRANT_UNSPECIFIED. Tudo ou nada."""
    active = ledger.active_scenario()
    if active is None or active.name != scenario:
        return ActionResult(False, "SCENARIO_NOT_ACTIVE", {"scenario": scenario})
    try:
        kind = CompanyType(company_type)
    except ValueError:
        return ActionResult(False, "INVALID_COMPANY_TYPE", {"type": repr(company_type)[:40]})
    try:
        with transaction.atomic():
            if Player.objects.select_for_update().filter(pk=player_id).first() is None:
                return ActionResult(False, "PLAYER_NOT_FOUND", {"player": player_id})
            if Company.objects.filter(founder_id=player_id, type=kind.value).count() >= params.MAX_COMPANIES_OF_TYPE:
                return ActionResult(False, "ANTITRUST_LIMIT", {"type": kind.value})
            now, cost = game_clock.now(), services.founding_cost(kind.value)
            sequence = Company.objects.filter(founder_id=player_id).count() + 1
            company = Company.objects.create(name=name, type=kind.value, founder_id=player_id, stars=params.INITIAL_STARS, founded_at=now, founding_sequence=sequence,
                                             founding_cost=int(cost.value), founding_key=f"scenario:{scenario}:{player_id}:{sequence}", explained={**cost.to_dict(), "scenario": scenario, "charged": False})
            Position.objects.create(company=company, kind=PositionKind.OWNER.value, salary=owner_salary, holder_id=player_id, created_at=now)
            account = ledger.get_or_create_account(AccountKind.COMPANY, company.pk)
            granted = ledger.grant_for_role(account.pk, f"{kind.value}_company")
            if not granted.ok:
                raise _Undo(granted)
            for key, units in sorted(stock_units.items()):
                product = catalog.get_product(key)
                if product is None:
                    raise _Undo(ActionResult(False, "UNKNOWN_PRODUCT", {"key": key}))
                moved = stock.apply_locked(company, product, units, StockOperation.SCENARIO, origin=f"scenario:{scenario}", destination=f"company:{company.pk}",
                                           key=f"scenario:{scenario}:{company.pk}:{key}", reference_kind="scenario", reference_id=scenario, at=now)
                if not moved.ok:
                    raise _Undo(moved)
            return ActionResult(True, "OK", {"company": company.pk, "account": account.pk})
    except _Undo as undo:
        return undo.result


def founding_problem(company: Company) -> Any:
    """Auditoria: a empresa de cenário aponta um cenário existente e não cobrou fundação. None = em ordem."""
    from ledger.models import LedgerScenario
    name = (company.explained or {}).get("scenario")
    if company.founding_key != f"scenario:{name}:{company.founder_id}:{company.founding_sequence}" or not LedgerScenario.objects.filter(name=name).exists():
        return {"founding_key": company.founding_key, "scenario": name}
    return None
