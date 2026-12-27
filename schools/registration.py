"""
Ações das Escolas no Action Registry (players.registry; design/21 §20). Nenhuma regra vive aqui: a disponibilidade vem da MESMA função
de recusa que a execução usa (`services.change_refusal`) e o efeito é o do serviço dono. Bots e jogadores usam o mesmo caminho.

  change_school  Trocar de escola   alvo = {"school": id}   (03 §2: só para outra escola do MESMO bairro)
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from players.registry import TARGET_PARAMS, ActionDescriptor, TargetSpec, register_action
from players.services import ActionResult

from . import expansion, private, services, staff, university

CHANGE_ID = "change_school"
CHANGE_KEYS = frozenset({"school"})


def _params(target) -> Optional[dict]:
    return target if isinstance(target, dict) and set(target) == CHANGE_KEYS else None


def _invalid(target) -> ActionResult:
    return ActionResult(False, "INVALID_PARAMS", {"action": CHANGE_ID, "expected": sorted(CHANGE_KEYS), "target": repr(target)[:80]})


def _check(player, now, bal, target) -> Optional[ActionResult]:
    if target is None:
        return None
    p = _params(target)
    return _invalid(target) if p is None else services.change_refusal(player.pk, p["school"])


def _execute(player_id: int, target: Any) -> ActionResult:
    p = _params(target)
    return _invalid(target) if p is None else services.change_school(player_id, p["school"])


def _preview(player, now, bal, target) -> Dict[str, Any]:
    p = _params(target) if target is not None else None
    if p is None or not isinstance(p["school"], int) or isinstance(p["school"], bool):
        return {}
    status = services.school_status(p["school"])
    return {} if status is None else {"school": status}


def register() -> None:
    register_action(
        ActionDescriptor(
            id=CHANGE_ID, name="Trocar de escola",
            requirements=("INVALID_PARAMS", "PLAYER_NOT_FOUND", "SCHOOL_NOT_FOUND", "NOT_ENROLLED", "ALREADY_ENROLLED_HERE",
                          "SCHOOL_IN_OTHER_NEIGHBORHOOD", "SCHOOL_FULL", "SCHOOL_CLOSED", "TUITION_NOT_SET", "INSUFFICIENT_FUNDS"),
            cost=(), target=TargetSpec(TARGET_PARAMS, required=True), effects=("enrollment_changed",)),
        check=_check, execute=_execute, preview=_preview)
    for action_id, name, refusal, execute, codes, effect in (
            ("enroll_course", "Matricular-se num curso universitário", university.enroll_refusal, university.enroll,
             ("INVALID_PARAMS", "UNKNOWN_COURSE", "ALREADY_GRADUATED", "ALREADY_IN_A_COURSE", "REQUIREMENTS_NOT_MET", "INSUFFICIENT_FUNDS"), "course_started"),
            ("set_course_price", "Definir o preço de um curso (Prefeito)", university.price_refusal, university.set_price,
             ("INVALID_PARAMS", "CITY_NOT_FOUND", "UNKNOWN_COURSE", "NO_OFFICE_HOLDER", "NOT_OFFICE_HOLDER", "COURSE_PRICE_OUTSIDE_LAW", "NOTHING_CHANGES"), "course_price_set"),
            ("set_school_budget", "Definir o orçamento de 30 dias da escola (Prefeito)", staff.budget_refusal, staff.set_budget,
             ("INVALID_PARAMS", "SCHOOL_NOT_FOUND", "NOT_A_PUBLIC_SCHOOL", "NO_OFFICE_HOLDER", "NOT_OFFICE_HOLDER", "NOTHING_CHANGES", "BUDGET_BELOW_SPENT", "AREA_BUDGET_EXCEEDED"), "school_budget_set"),
            ("set_school_salary", "Mudar um salário da escola", staff.salary_refusal, staff.set_salary,
             ("INVALID_PARAMS", "POSITION_NOT_FOUND", "NOT_DIRECTOR", "NOT_OFFICE_HOLDER", "NOTHING_CHANGES", "SCHOOL_BUDGET_NOT_SET", "SCHOOL_BUDGET_EXCEEDED"), "school_salary_changed"),
            ("buy_school_materials", "Comprar materiais para a escola (Diretor)", staff.buy_refusal, staff.buy_materials,
             ("INVALID_PARAMS", "SCHOOL_NOT_FOUND", "NOT_DIRECTOR", "OFFER_NOT_OPEN", "CONFLICT_OF_INTEREST", "QUANTITY_NOT_AVAILABLE", "MATERIALS_FULL", "SCHOOL_BUDGET_NOT_SET", "SCHOOL_BUDGET_EXCEEDED", "INSUFFICIENT_FUNDS"), "materials_bought"),
            ("set_school_tuition", "Definir a mensalidade (escola particular)", private.tuition_refusal, private.set_tuition,
             ("INVALID_PARAMS", "SCHOOL_NOT_FOUND", "NOT_OWNER", "PERMISSION_NOT_GRANTED", "TUITION_ABOVE_LAW", "NOTHING_CHANGES"), "tuition_set"),
            ("supply_private_school", "Levar materiais à escola particular", private.supply_refusal, private.supply,
             ("INVALID_PARAMS", "SCHOOL_NOT_FOUND", "NOT_OWNER", "PERMISSION_NOT_GRANTED", "INSUFFICIENT_STOCK", "MATERIALS_FULL"), "materials_supplied"),
            ("open_school_expansion", "Ampliar a escola (próxima estrela)", expansion.open_refusal, expansion.open_expansion,
             ("INVALID_PARAMS", "SCHOOL_NOT_FOUND", "NOT_OWNER", "NOT_OFFICE_HOLDER", "GOVERNMENT_IN_DEFAULT", "MAX_STARS", "EXPANSION_RUNNING", "SCHOOL_QUALITY_TOO_LOW", "PRICE_ABOVE_CEILING", "AREA_BUDGET_EXCEEDED", "INSUFFICIENT_FUNDS"),
             "school_expansion_opened"),
            ("cancel_school_expansion", "Cancelar a ampliação da escola", expansion.cancel_refusal, expansion.cancel, ("INVALID_PARAMS", "WORK_NOT_ACTIVE", "NOT_OWNER", "NOT_OFFICE_HOLDER", "CONTRACT_IN_FORCE"), "school_expansion_cancelled"),
            ("take_school_expansion", "Assumir a ampliação de uma escola (Construtora)", expansion.take_refusal, expansion.take,
             ("INVALID_PARAMS", "WORK_NOT_OPEN", "NOT_OWNER", "PERMISSION_NOT_GRANTED", "CONFLICT_OF_INTEREST", "COMPANY_TYPE_CANNOT_BUILD", "STARS_TOO_LOW", "CONSTRUCTION_ACTIVE"), "construction_started"),
            ("appoint_director", "Nomear Diretor de escola (Prefeito)", staff.appoint_refusal, staff.appoint_director,
             ("INVALID_PARAMS", "SCHOOL_NOT_FOUND", "NOT_A_PUBLIC_SCHOOL", "NOT_OFFICE_HOLDER", "PLAYER_NOT_FOUND", "DIRECTOR_ALREADY_APPOINTED", "ALREADY_EMPLOYED", "DIPLOMA_REQUIRED", "SCHOOL_BUDGET_NOT_SET", "SCHOOL_BUDGET_EXCEEDED"), "director_appointed"),
            ("open_teacher_position", "Abrir vaga de professor (Diretor)", staff.open_refusal, staff.open_position, ("INVALID_PARAMS", "SCHOOL_NOT_FOUND", "NOT_DIRECTOR"), "teacher_position_opened"),
            ("apply_teacher", "Candidatar-se a professor", staff.apply_refusal, staff.apply_teacher, ("POSITION_NOT_OPEN", "ALREADY_APPLIED", "ALREADY_EMPLOYED", "DIPLOMA_REQUIRED"), "teacher_application"),
            ("hire_teacher", "Contratar professor (Diretor)", staff.hire_refusal, staff.hire_teacher,
             ("INVALID_PARAMS", "APPLICATION_NOT_PENDING", "NOT_DIRECTOR", "ALREADY_EMPLOYED", "DIPLOMA_REQUIRED", "SCHOOL_BUDGET_NOT_SET", "SCHOOL_BUDGET_EXCEEDED"), "teacher_hired"),
            ("dismiss_school_staff", "Dispensar da escola", staff.dismiss_refusal, staff.dismiss_staff, ("POSITION_NOT_FOUND", "NOT_DIRECTOR", "NOT_OFFICE_HOLDER"), "school_staff_dismissed")):
        register_action(ActionDescriptor(id=action_id, name=name, requirements=codes, cost=(), target=TargetSpec(TARGET_PARAMS, required=True), effects=(effect,)),
                        check=lambda player, now, bal, target, fn=refusal: None if target is None else fn(player.pk, target, now), execute=execute, preview=lambda player, now, bal, target: {})
    for action_id, name, refusal, execute, code, effect in (
            ("leave_course", "Interromper o curso", university.leave_refusal, university.leave, "NOT_IN_A_COURSE", "course_paused"),
            ("resign_school", "Pedir demissão da escola", staff.resign_refusal, staff.resign, "NOT_SCHOOL_STAFF", "school_job_ended")):
        register_action(ActionDescriptor(id=action_id, name=name, requirements=(code,), cost=(), target=TargetSpec(), effects=(effect,)),
                        check=lambda player, now, bal, target, fn=refusal: fn(player.pk), execute=lambda player_id, target, fn=execute: fn(player_id), preview=lambda player, now, bal, target: {})
