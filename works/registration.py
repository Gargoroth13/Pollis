"""
Obras públicas no Action Registry (21 §20).

  create_public_work  Abrir obra pública (quem ocupa o cargo)   alvo = {"government": {"level", "id"}, "kind", "lot", "price_cents", "goal"}
  cancel_public_work  Cancelar obra pública                      alvo = {"work": id}
  take_public_work    Assumir obra pública (Construtora)          alvo = {"work": id, "company": id}
"""
from __future__ import annotations

from typing import Any, Dict

from players.registry import TARGET_PARAMS, ActionDescriptor, TargetSpec, register_action

from . import services


def _create_preview(player, now, bal, target) -> Dict[str, Any]:
    kind = target.get("kind") if isinstance(target, dict) else None
    return {"price_ceiling": services.price_ceiling(kind)} if kind in services.kinds() else {}


def register() -> None:
    for action_id, name, refusal, execute, codes, effect, preview in (
            ("create_public_work", "Abrir obra pública", services.create_refusal, services.create_work,
             ("INVALID_PARAMS", "INVALID_GOAL", "INVALID_GOVERNMENT", "GOVERNMENT_NOT_FOUND", "NO_OFFICE_HOLDER", "NOT_OFFICE_HOLDER", "UNKNOWN_PROJECT", "LOT_NOT_FOUND", "LOT_NOT_AVAILABLE",
              "LOT_OUTSIDE_TERRITORY", "LOT_RESERVED", "LOT_OCCUPIED", "LOT_USE_NOT_ALLOWED", "PRICE_ABOVE_CEILING", "INSUFFICIENT_FUNDS", "AREA_BUDGET_EXCEEDED", "DEFICIT_CEILING"),
             "public_work_opened", _create_preview),
            ("cancel_public_work", "Cancelar obra pública", services.cancel_refusal, services.cancel_work,
             ("INVALID_PARAMS", "WORK_NOT_ACTIVE", "NO_OFFICE_HOLDER", "NOT_OFFICE_HOLDER", "CONTRACT_IN_FORCE"), "public_work_cancelled", None),
            ("take_public_work", "Assumir obra pública", services.take_refusal, services.take_work,
             ("INVALID_PARAMS", "WORK_NOT_OPEN", "NOT_OWNER", "CONFLICT_OF_INTEREST", "COMPANY_TYPE_CANNOT_BUILD", "STARS_TOO_LOW", "CONSTRUCTION_ACTIVE"), "construction_started", None)):
        register_action(ActionDescriptor(id=action_id, name=name, requirements=codes, cost=(), target=TargetSpec(TARGET_PARAMS, required=True), effects=(effect,)),
                        check=lambda player, now, bal, target, fn=refusal: None if target is None else fn(player.pk, target, now), execute=execute,
                        preview=preview or (lambda player, now, bal, target: {}))
