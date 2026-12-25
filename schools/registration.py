"""
Ações das Escolas no Action Registry (players.registry; design/21 §20). Nenhuma regra vive aqui: a disponibilidade vem da MESMA função
de recusa que a execução usa (`services.change_refusal`) e o efeito é o do serviço dono. Bots e jogadores usam o mesmo caminho.

  change_school  Trocar de escola   alvo = {"school": id}   (03 §2: só para outra escola do MESMO bairro)
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from players.registry import TARGET_PARAMS, ActionDescriptor, TargetSpec, register_action
from players.services import ActionResult

from . import services, staff, university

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
                          "SCHOOL_IN_OTHER_NEIGHBORHOOD", "SCHOOL_FULL"),
            cost=(), target=TargetSpec(TARGET_PARAMS, required=True), effects=("enrollment_changed",)),
        check=_check, execute=_execute, preview=_preview)
    for action_id, name, refusal, execute, codes, effect in (
            ("enroll_course", "Matricular-se num curso universitário", university.enroll_refusal, university.enroll,
             ("INVALID_PARAMS", "UNKNOWN_COURSE", "ALREADY_GRADUATED", "ALREADY_IN_A_COURSE", "REQUIREMENTS_NOT_MET"), "course_started"),
            ("set_school_allowance", "Definir quanto a escola gasta por dia (Prefeito)", staff.allowance_refusal, staff.set_allowance,
             ("INVALID_PARAMS", "SCHOOL_NOT_FOUND", "SCHOOL_BUDGET_RULES_PENDING", "PRIVATE_SCHOOL_RULES_PENDING", "NO_OFFICE_HOLDER", "NOT_OFFICE_HOLDER"), "allowance_set"),
            ("appoint_director", "Nomear Diretor de escola (Prefeito)", staff.appoint_refusal, staff.appoint_director,
             ("INVALID_PARAMS", "SCHOOL_BUDGET_RULES_PENDING", "SCHOOL_NOT_FOUND", "NOT_OFFICE_HOLDER", "PLAYER_NOT_FOUND", "DIRECTOR_ALREADY_APPOINTED", "ALREADY_EMPLOYED", "ALLOWANCE_NOT_SET", "ALLOWANCE_EXCEEDED"), "director_appointed"),
            ("open_teacher_position", "Abrir vaga de professor (Diretor)", staff.open_refusal, staff.open_position, ("INVALID_PARAMS", "SCHOOL_NOT_FOUND", "NOT_DIRECTOR"), "teacher_position_opened"),
            ("apply_teacher", "Candidatar-se a professor", staff.apply_refusal, staff.apply_teacher, ("POSITION_NOT_OPEN", "ALREADY_APPLIED", "ALREADY_EMPLOYED"), "teacher_application"),
            ("hire_teacher", "Contratar professor (Diretor)", staff.hire_refusal, staff.hire_teacher,
             ("INVALID_PARAMS", "APPLICATION_NOT_PENDING", "NOT_DIRECTOR", "ALREADY_EMPLOYED", "ALLOWANCE_NOT_SET", "ALLOWANCE_EXCEEDED"), "teacher_hired"),
            ("dismiss_school_staff", "Dispensar da escola", staff.dismiss_refusal, staff.dismiss_staff, ("POSITION_NOT_FOUND", "NOT_DIRECTOR", "NOT_OFFICE_HOLDER"), "school_staff_dismissed")):
        register_action(ActionDescriptor(id=action_id, name=name, requirements=codes, cost=(), target=TargetSpec(TARGET_PARAMS, required=True), effects=(effect,)),
                        check=lambda player, now, bal, target, fn=refusal: None if target is None else fn(player.pk, target, now), execute=execute, preview=lambda player, now, bal, target: {})
    for action_id, name, refusal, execute, code, effect in (
            ("leave_course", "Interromper o curso", university.leave_refusal, university.leave, "NOT_IN_A_COURSE", "course_paused"),
            ("resign_school", "Pedir demissão da escola", staff.resign_refusal, staff.resign, "NOT_SCHOOL_STAFF", "school_job_ended")):
        register_action(ActionDescriptor(id=action_id, name=name, requirements=(code,), cost=(), target=TargetSpec(), effects=(effect,)),
                        check=lambda player, now, bal, target, fn=refusal: fn(player.pk), execute=lambda player_id, target, fn=execute: fn(player_id), preview=lambda player, now, bal, target: {})
