"""
Ações das Empresas no Action Registry (players.registry; design/21 §20). Nenhuma regra vive aqui: a disponibilidade vem das MESMAS
funções de recusa que a execução usa, o efeito é o do serviço dono e o feedback vem dos `Explained` (20). Bots e jogadores
reais usam o mesmo caminho (CLAUDE.md §5.4).

  found_company  Fundar empresa   alvo = {"type": tipo, "name": texto, "owner_salary_cents": n}
  fund_company   Aportar capital  alvo = {"company": id, "amount_cents": n}
  upgrade_company, renounce_owner_pay, reactivate_owner_pay   alvo = {"company": id}   (D-01 e D-11, GD 2026-12-24)
  distribute_profit  Distribuir lucro  alvo = {"company": id, "amount_cents": n}   (02 complemento D)

Cargos e mural (P1.04b; `jobs`): só o Dono abre/fecha vaga, aprova, rejeita e demite (GD 2026-10-19).
  open_position         Abrir vaga        alvo = {"company": id, "kind": cargo, "salary_cents": n, "requirements": {skill: nível}}
  close_position        Fechar vaga       alvo = {"position": id}
  apply_position        Candidatar-se     alvo = {"position": id}
  withdraw_application  Retirar candidatura  alvo = {"application": id}
  approve_application   Aprovar candidato    alvo = {"application": id}
  reject_application    Rejeitar candidato   alvo = {"application": id}
  dismiss_employee      Demitir funcionário  alvo = {"position": id}
  resign                Pedir demissão       sem alvo

Produção (P1.04c; `production`): só o Dono escolhe/troca o produto.
  set_production        Definir produção     alvo = {"company": id, "product": chave do catálogo}

Obra da Construtora (P1.04e; `construction`): só o Dono escolhe e inicia a obra.
  start_construction    Iniciar obra         alvo = {"company": id, "project": chave do projeto, ["lot": id]}
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from players.registry import TARGET_PARAMS, ActionDescriptor, TargetSpec, register_action
from players.services import ActionResult

from . import architects, construction, delegation, jobs, payroll, production, profit, services, upgrades
from .models import Company

FOUND_ID = "found_company"
FUND_ID = "fund_company"
FOUND_KEYS = frozenset({"type", "name", "owner_salary_cents"})
FUND_KEYS = frozenset({"company", "amount_cents"})


def _invalid(action: str, keys, target) -> ActionResult:
    return ActionResult(False, "INVALID_PARAMS", {"action": action, "expected": sorted(keys), "target": repr(target)[:80]})


def _params(target, keys) -> Optional[dict]:
    return target if isinstance(target, dict) and set(target) == keys else None


def _found_check(player, now, bal, target) -> Optional[ActionResult]:
    if target is None:
        return None
    p = _params(target, FOUND_KEYS)
    return _invalid(FOUND_ID, FOUND_KEYS, target) if p is None else services.founding_refusal(
        player.pk, p["type"], p["name"], p["owner_salary_cents"])


def _found_execute(player_id: int, target: Any) -> ActionResult:
    p = _params(target, FOUND_KEYS)
    return _invalid(FOUND_ID, FOUND_KEYS, target) if p is None else services.found_company(
        player_id, p["type"], p["name"], p["owner_salary_cents"])


def _found_preview(player, now, bal, target) -> Dict[str, Any]:
    p = _params(target, FOUND_KEYS) if target is not None else None
    if p is None or not isinstance(p["type"], str):
        return {}
    cost = services.founding_cost(p["type"])
    return {} if cost is None else {"cost": cost, "cost_cents": int(cost.value)}


def _fund_check(player, now, bal, target) -> Optional[ActionResult]:
    if target is None:
        return None
    p = _params(target, FUND_KEYS)
    return _invalid(FUND_ID, FUND_KEYS, target) if p is None else services.contribution_refusal(
        player.pk, p["company"], p["amount_cents"])


def _fund_execute(player_id: int, target: Any) -> ActionResult:
    p = _params(target, FUND_KEYS)
    return _invalid(FUND_ID, FUND_KEYS, target) if p is None else services.fund_company(
        player_id, p["company"], p["amount_cents"])


def _fund_preview(player, now, bal, target) -> Dict[str, Any]:
    return {}


PROFIT_ID = "distribute_profit"


def _profit_check(player, now, bal, target) -> Optional[ActionResult]:
    if target is None:
        return None
    p = _params(target, FUND_KEYS)
    return _invalid(PROFIT_ID, FUND_KEYS, target) if p is None else profit.distribution_refusal(player.pk, p["company"], p["amount_cents"])


def _profit_execute(player_id: int, target: Any) -> ActionResult:
    p = _params(target, FUND_KEYS)
    return _invalid(PROFIT_ID, FUND_KEYS, target) if p is None else profit.distribute_profit(player_id, p["company"], p["amount_cents"])


def _profit_preview(player, now, bal, target) -> Dict[str, Any]:
    """Quanto pode ser distribuído e por quê (só para o Dono da empresa informada)."""
    p = _params(target, FUND_KEYS) if target is not None else None
    if p is None or isinstance(p["company"], bool) or not isinstance(p["company"], int) or services.owner_of(p["company"]) != player.pk:
        return {}
    limit = profit.distributable(p["company"], now)
    return {"distributable": limit, "distributable_cents": int(limit.value)}


COMPANY_ONLY = frozenset({"company"})


def _company_action(action_id: str, name: str, refusal, execute, requirements, effects, cost=(), preview=None) -> None:
    """Ação do Dono cujo único alvo é a empresa: {"company": id}."""
    def check(player, now, bal, target):
        if target is None:
            return None
        p = _params(target, COMPANY_ONLY)
        return _invalid(action_id, COMPANY_ONLY, target) if p is None else refusal(player.pk, p["company"])

    def run(player_id: int, target: Any) -> ActionResult:
        p = _params(target, COMPANY_ONLY)
        return _invalid(action_id, COMPANY_ONLY, target) if p is None else execute(player_id, p["company"])

    def show(player, now, bal, target):
        p = _params(target, COMPANY_ONLY) if target is not None else None
        return {} if p is None or preview is None or not isinstance(p["company"], int) else preview(player, p["company"])

    register_action(ActionDescriptor(id=action_id, name=name, requirements=("INVALID_PARAMS", "COMPANY_NOT_FOUND", "NOT_OWNER", *requirements), cost=cost,
                                     target=TargetSpec(TARGET_PARAMS, required=True), effects=effects), check=check, execute=run, preview=show)


def _upgrade_preview(player, company_id: int) -> Dict[str, Any]:
    company = Company.objects.filter(pk=company_id).first()
    cost = None if company is None else upgrades.cost_of(company.type, company.stars + 1)
    return {} if cost is None else {"stars": company.stars + 1, "cost": cost, "cost_cents": int(cost.value)}


def _register_owner_decisions() -> None:
    _company_action("upgrade_company", "Melhorar a empresa (próxima estrela)", upgrades.upgrade_refusal, upgrades.upgrade_company,
                    ("COMPANY_NOT_OPERATING", "MAX_STARS", "COMPANY_IN_DEFAULT", "COMPANY_NOT_LOCATED", "BUILDING_REQUIRED", "BUILDING_LEVEL_TOO_LOW", "INSUFFICIENT_FUNDS"),
                    ("star_gained", "upgrade_paid_by_the_company"), cost=("company_money",), preview=_upgrade_preview)
    _company_action("renounce_owner_pay", "Renunciar ao próprio salário futuro de Dono", payroll.renunciation_refusal, payroll.renounce_owner_pay,
                    ("NO_OWNER_SALARY", "ALREADY_RENOUNCED"), ("future_owner_pay_stops",))
    _company_action("reactivate_owner_pay", "Voltar a receber o salário de Dono", payroll.reactivation_refusal, payroll.reactivate_owner_pay,
                    ("NOT_RENOUNCED", "COOLDOWN_ACTIVE", "COMPANY_IN_DEFAULT"), ("future_owner_pay_resumes",))


def _register_delegation() -> None:
    for action_id, name, refusal, execute, codes, effect in (
            ("grant_administrator", "Dar poderes a um Administrador", delegation.grant_refusal, delegation.grant,
             ("INVALID_PARAMS", "INVALID_PERMISSIONS", "COMPANY_NOT_FOUND", "NOT_OWNER", "NOT_AN_ADMINISTRATOR", "NOTHING_CHANGES"), "administrator_granted"),
            ("revoke_administrator", "Retirar os poderes de um Administrador", delegation.revoke_refusal, delegation.revoke, ("INVALID_PARAMS", "NOT_OWNER", "NOTHING_GRANTED"), "administrator_revoked")):
        register_action(ActionDescriptor(id=action_id, name=name, requirements=codes, cost=(), target=TargetSpec(TARGET_PARAMS, required=True), effects=(effect,)),
                        check=lambda player, now, bal, target, fn=refusal: None if target is None else fn(player.pk, target, now), execute=execute, preview=lambda player, now, bal, target: {})


def _register_architects() -> None:
    for action_id, name, refusal, execute, codes, effect in (
            ("offer_architect_project", "Contratar arquiteto autônomo para uma obra", architects.offer_refusal, architects.offer,
             ("INVALID_PARAMS", "UNKNOWN_PROJECT", "NOT_OWNER", "PERMISSION_NOT_GRANTED", "ADMINISTRATOR_LIMIT", "COMPANY_TYPE_CANNOT_BUILD", "PLAYER_NOT_FOUND", "DIPLOMA_REQUIRED", "ALREADY_APPLIED", "INSUFFICIENT_FUNDS"), "architect_offered"),
            ("accept_architect_project", "Aceitar um projeto de arquitetura", architects.accept_refusal, architects.accept, ("PROPOSAL_NOT_FOUND", "COMPANY_NOT_OPERATING", "COMPANY_WITHOUT_FUNDS"), "architect_accepted"),
            ("end_architect_project", "Encerrar um projeto de arquitetura", architects.end_refusal, architects.end, ("PROPOSAL_NOT_FOUND", "NOT_OWNER"), "architect_ended")):
        register_action(ActionDescriptor(id=action_id, name=name, requirements=codes, cost=(), target=TargetSpec(TARGET_PARAMS, required=True), effects=(effect,)),
                        check=lambda player, now, bal, target, fn=refusal: None if target is None else fn(player.pk, target, now), execute=execute, preview=lambda player, now, bal, target: {})


OPEN_ID, CLOSE_ID, APPLY_ID = "open_position", "close_position", "apply_position"
WITHDRAW_ID, APPROVE_ID, REJECT_ID = "withdraw_application", "approve_application", "reject_application"
DISMISS_ID, RESIGN_ID = "dismiss_employee", "resign"
OPEN_KEYS = frozenset({"company", "kind", "salary_cents", "requirements"})
POSITION_KEYS = frozenset({"position"})
APPLICATION_KEYS = frozenset({"application"})


def _open_check(player, now, bal, target) -> Optional[ActionResult]:
    if target is None:
        return None
    p = _params(target, OPEN_KEYS)
    return _invalid(OPEN_ID, OPEN_KEYS, target) if p is None else jobs.open_position_refusal(
        player.pk, p["company"], p["kind"], p["salary_cents"], p["requirements"])


def _open_execute(player_id: int, target: Any) -> ActionResult:
    p = _params(target, OPEN_KEYS)
    return _invalid(OPEN_ID, OPEN_KEYS, target) if p is None else jobs.open_position(
        player_id, p["company"], p["kind"], p["salary_cents"], p["requirements"])


def _single(action_id: str, keys, field: str, refusal_fn, execute_fn):
    """Ação de um só parâmetro (`position` ou `application`): disponibilidade e execução usam as mesmas funções do `jobs`."""
    def check(player, now, bal, target) -> Optional[ActionResult]:
        if target is None:
            return None
        p = _params(target, keys)
        return _invalid(action_id, keys, target) if p is None else refusal_fn(player.pk, p[field])

    def execute(player_id: int, target: Any) -> ActionResult:
        p = _params(target, keys)
        return _invalid(action_id, keys, target) if p is None else execute_fn(player_id, p[field])

    return check, execute


def _no_preview(player, now, bal, target) -> Dict[str, Any]:
    return {}


def _resign_check(player, now, bal, target) -> Optional[ActionResult]:
    return jobs.resign_refusal(player.pk)


def _resign_execute(player_id: int, target: Any) -> ActionResult:
    return jobs.resign(player_id)


def _register_jobs() -> None:
    register_action(
        ActionDescriptor(
            id=OPEN_ID, name="Abrir vaga no mural",
            requirements=("INVALID_PARAMS", "COMPANY_NOT_FOUND", "NOT_OWNER", "INVALID_POSITION_KIND",
                          "POSITION_KIND_NOT_ALLOWED", "INVALID_SALARY", "SUPPORT_LIMIT_REACHED", "INVALID_REQUIREMENTS"),
            cost=(), target=TargetSpec(TARGET_PARAMS, required=True), effects=("position_opened",)),
        check=_open_check, execute=_open_execute, preview=_no_preview)
    for action_id, name, keys, field, refusal_fn, execute_fn, reqs, effects in (
            (CLOSE_ID, "Fechar vaga", POSITION_KEYS, "position", jobs.close_position_refusal, jobs.close_position,
             ("INVALID_PARAMS", "POSITION_NOT_FOUND", "NOT_OWNER", "POSITION_NOT_OPEN"), ("position_closed",)),
            (APPLY_ID, "Candidatar-se a uma vaga", POSITION_KEYS, "position", jobs.apply_refusal, jobs.apply_to_position,
             ("INVALID_PARAMS", "POSITION_NOT_FOUND", "POSITION_NOT_OPEN", "OWNER_CANNOT_HOLD_POSITION", "ALREADY_APPLIED",
              "REQUIREMENTS_NOT_MET"),
             ("application_created",)),
            (WITHDRAW_ID, "Retirar candidatura", APPLICATION_KEYS, "application", jobs.withdraw_refusal,
             jobs.withdraw_application, ("INVALID_PARAMS", "APPLICATION_NOT_FOUND", "NOT_APPLICANT", "APPLICATION_NOT_PENDING"),
             ("application_withdrawn",)),
            (APPROVE_ID, "Aprovar candidato", APPLICATION_KEYS, "application", jobs.approve_refusal, jobs.approve_application,
             ("INVALID_PARAMS", "APPLICATION_NOT_FOUND", "NOT_OWNER", "APPLICATION_NOT_PENDING", "POSITION_NOT_OPEN",
              "OWNER_CANNOT_HOLD_POSITION", "ALREADY_EMPLOYED", "REQUIREMENTS_NOT_MET"), ("employee_hired",)),
            (REJECT_ID, "Rejeitar candidato", APPLICATION_KEYS, "application", jobs.reject_refusal, jobs.reject_application,
             ("INVALID_PARAMS", "APPLICATION_NOT_FOUND", "NOT_OWNER", "APPLICATION_NOT_PENDING"), ("application_rejected",)),
            (DISMISS_ID, "Demitir funcionário", POSITION_KEYS, "position", jobs.dismiss_refusal, jobs.dismiss,
             ("INVALID_PARAMS", "POSITION_NOT_FOUND", "NOT_OWNER", "CANNOT_DISMISS_OWNER", "POSITION_NOT_FILLED"),
             ("employee_dismissed",))):
        check, execute = _single(action_id, keys, field, refusal_fn, execute_fn)
        register_action(
            ActionDescriptor(id=action_id, name=name, requirements=reqs, cost=(), target=TargetSpec(TARGET_PARAMS, required=True),
                             effects=effects),
            check=check, execute=execute, preview=_no_preview)
    register_action(
        ActionDescriptor(id=RESIGN_ID, name="Pedir demissão", requirements=("NOT_EMPLOYED",), cost=(), target=TargetSpec(),
                         effects=("employee_resigned",)),
        check=_resign_check, execute=_resign_execute, preview=_no_preview)


SET_PRODUCTION_ID = "set_production"
SET_PRODUCTION_KEYS = frozenset({"company", "product"})


def _set_production_check(player, now, bal, target) -> Optional[ActionResult]:
    if target is None:
        return None
    p = _params(target, SET_PRODUCTION_KEYS)
    return _invalid(SET_PRODUCTION_ID, SET_PRODUCTION_KEYS, target) if p is None else production.selection_refusal(
        player.pk, p["company"], p["product"], now)


def _set_production_execute(player_id: int, target: Any) -> ActionResult:
    p = _params(target, SET_PRODUCTION_KEYS)
    return _invalid(SET_PRODUCTION_ID, SET_PRODUCTION_KEYS, target) if p is None else production.set_production(
        player_id, p["company"], p["product"])


def _register_production() -> None:
    register_action(
        ActionDescriptor(
            id=SET_PRODUCTION_ID, name="Definir produção da empresa",
            requirements=("INVALID_PARAMS", "COMPANY_NOT_FOUND", "NOT_OWNER", "COMPANY_TYPE_CANNOT_PRODUCE", "UNKNOWN_PRODUCT",
                          "PRODUCT_NOT_FOR_COMPANY_TYPE", "MATRIX_SITE_UNDEFINED", "TERRAIN_TYPE_UNDEFINED", "PRODUCT_NOT_IN_TERRAIN", "PRODUCT_OUTSIDE_TERRAIN_CATEGORY",
                          "PRODUCTION_NOT_READY", "STARS_TOO_LOW", "ALREADY_PRODUCING", "COOLDOWN_ACTIVE",
                          "INSUFFICIENT_FUNDS"),
            cost=(), target=TargetSpec(TARGET_PARAMS, required=True), effects=("production_selected", "setup_started")),
        check=_set_production_check, execute=_set_production_execute, preview=_no_preview)


START_CONSTRUCTION_ID = "start_construction"
START_CONSTRUCTION_KEYS = frozenset({"company", "project"})
START_CONSTRUCTION_OPTIONAL = frozenset({"lot"})             # P1.07: lote da obra (10 §5, §28)


def _start_params(target) -> Optional[dict]:
    ok = isinstance(target, dict) and START_CONSTRUCTION_KEYS <= set(target) <= START_CONSTRUCTION_KEYS | START_CONSTRUCTION_OPTIONAL
    return None if not ok else {"lot": None, **target}


def _start_construction_check(player, now, bal, target) -> Optional[ActionResult]:
    if target is None:
        return None
    p = _start_params(target)
    return _invalid(START_CONSTRUCTION_ID, START_CONSTRUCTION_KEYS, target) if p is None else construction.start_refusal(
        player.pk, p["company"], p["project"], p["lot"])


def _start_construction_execute(player_id: int, target: Any) -> ActionResult:
    p = _start_params(target)
    return _invalid(START_CONSTRUCTION_ID, START_CONSTRUCTION_KEYS, target) if p is None else construction.start_construction(
        player_id, p["company"], p["project"], p["lot"])


def _register_construction() -> None:
    register_action(
        ActionDescriptor(
            id=START_CONSTRUCTION_ID, name="Iniciar obra da Construtora",
            requirements=("INVALID_PARAMS", "COMPANY_NOT_FOUND", "NOT_OWNER", "COMPANY_TYPE_CANNOT_BUILD", "UNKNOWN_PROJECT",
                          "STARS_TOO_LOW", "CONSTRUCTION_ACTIVE", "LOT_NOT_SUPPORTED", "LOT_NOT_FOUND", "LOT_NOT_OWNED_BY_BUILDER",
                          "LOT_OCCUPIED", "LOT_USE_NOT_ALLOWED", "LOT_RESERVED"),
            cost=(), target=TargetSpec(TARGET_PARAMS, required=True), effects=("construction_started",)),
        check=_start_construction_check, execute=_start_construction_execute, preview=_no_preview)


def register() -> None:
    _register_jobs()
    _register_production()
    _register_construction()
    _register_owner_decisions()
    _register_delegation()
    _register_architects()
    register_action(
        ActionDescriptor(
            id=FOUND_ID, name="Fundar empresa",
            requirements=("INVALID_PARAMS", "INVALID_COMPANY_TYPE", "INVALID_NAME", "INVALID_SALARY", "INSUFFICIENT_FUNDS"),
            cost=("money",), target=TargetSpec(TARGET_PARAMS, required=True),
            effects=("company_founded", "owner_position_created", "founding_fee_charged")),
        check=_found_check, execute=_found_execute, preview=_found_preview)
    register_action(
        ActionDescriptor(
            id=FUND_ID, name="Aportar capital na empresa",
            requirements=("INVALID_PARAMS", "INVALID_AMOUNT", "COMPANY_NOT_FOUND", "NOT_OWNER", "INSUFFICIENT_FUNDS"),
            cost=("money",), target=TargetSpec(TARGET_PARAMS, required=True), effects=("capital_contributed",)),
        check=_fund_check, execute=_fund_execute, preview=_fund_preview)
    register_action(
        ActionDescriptor(
            id=PROFIT_ID, name="Distribuir lucro da empresa",
            requirements=("INVALID_PARAMS", "INVALID_AMOUNT", "COMPANY_NOT_FOUND", "NOT_OWNER", "COMPANY_IN_DEFAULT", "PROFIT_NOT_DISTRIBUTABLE"),
            cost=(), target=TargetSpec(TARGET_PARAMS, required=True), effects=("profit_distributed", "income_tax_withheld")),
        check=_profit_check, execute=_profit_execute, preview=_profit_preview)
