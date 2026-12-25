"""
Compras públicas no Action Registry. O contrato usa as ações de Contratos (`propose_contract`, `accept_contract`, …), com `type = "government"`.

  supply_school   Levar Materiais escolares do estoque do Município a uma escola pública (Prefeito ou Diretor)   alvo = {"school": id, "quantity": n}
"""
from players.registry import TARGET_PARAMS, ActionDescriptor, TargetSpec, register_action

from . import services


def register() -> None:
    register_action(ActionDescriptor(id="supply_school", name="Levar materiais a uma escola", cost=(), target=TargetSpec(TARGET_PARAMS, required=True), effects=("school_supplied",),
                                     requirements=("INVALID_PARAMS", "SCHOOL_NOT_FOUND", "NO_OFFICE_HOLDER", "NOT_OFFICE_HOLDER", "INSUFFICIENT_PUBLIC_STOCK", "MATERIALS_FULL")),
                    check=lambda player, now, bal, target: None if target is None else services.supply_school_refusal(player.pk, target, now), execute=services.supply_school,
                    preview=lambda player, now, bal, target: {})
