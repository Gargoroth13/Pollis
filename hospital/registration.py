"""Ações da saúde pública no Action Registry (mandato do GD de 2026-12-27, parte 3). As regras vivem em `policy`."""
from __future__ import annotations

from players.registry import TARGET_PARAMS, ActionDescriptor, TargetSpec, register_action

from . import policy


def register() -> None:
    office = ("INVALID_PARAMS", "CITY_NOT_FOUND", "NO_OFFICE_HOLDER", "NOT_OFFICE_HOLDER")
    for action_id, name, refusal, execute, codes, cost, effect in (
            ("set_hospital_policy", "Definir a comida do hospital (Prefeito)", policy.policy_refusal, policy.set_policy,
             (*office, "INVALID_COPAY", "INVALID_RESERVE", "RESERVE_ABOVE_STORAGE", "NOTHING_CHANGES"), (), "hospital_policy_set"),
            ("buy_hospital_food", "Comprar comida para o hospital (Prefeito)", policy.purchase_refusal, policy.buy_food,
             (*office, "OFFER_NOT_OPEN", "NOT_FOOD", "CONFLICT_OF_INTEREST", "QUANTITY_NOT_AVAILABLE", "PUBLIC_STORAGE_FULL", "INSUFFICIENT_FUNDS", "AREA_BUDGET_EXCEEDED"), ("public_money",), "hospital_supplied")):
        register_action(ActionDescriptor(id=action_id, name=name, requirements=codes, cost=cost, target=TargetSpec(TARGET_PARAMS, required=True), effects=(effect,)),
                        check=lambda player, now, bal, target, fn=refusal: None if target is None else fn(player.pk, target, now), execute=execute, preview=lambda player, now, bal, target: {})
