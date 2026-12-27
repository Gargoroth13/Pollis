"""
Trabalho do político (06 §06.12): "cada ação administrativa relevante possui um custo de Energia definido para aquela ação". A ação É o trabalho do cargo: não há pagamento por clique.

A lista é a dos exemplos do 06 §06.12 que já existem no jogo. O valor (`Balance.energy_cost_administrative`) é `[PROV]`: número de balanceamento (06 §06.34; GD 2026-10-14, Q3).
O registro de ações cobra a Energia na mesma transação da ação e só quando ela dá certo; sem Energia a ação aparece indisponível, para humanos e Bots.
"""
from __future__ import annotations

from dataclasses import replace

from django.db import transaction

from .rules import q

from . import services
from .services import ActionResult

ACTIONS = frozenset({
    "budget_transfer", "set_budget_plan", "confirm_budget_plan", "issue_bond",                     # distribuir orçamento, repasses
    "create_public_work", "open_public_auction", "set_school_budget", "set_school_salary", "set_course_price", "set_hospital_policy", "buy_hospital_food", "set_army_vacancies",     # ações administrativas do cargo
    "appoint_director",                                                                            # nomear diretores
    "propose_law", "suggest_law", "adopt_suggestion", "sanction_proposal", "veto_proposal",        # propor, encaminhar, sancionar e vetar
})


def _refusal(player, bal):
    cost = bal.energy_cost_administrative
    return None if player.energy >= cost else ActionResult(False, "INSUFFICIENT_ENERGY", {"energy": str(player.energy), "required": str(cost)})


def charged(entry):
    """A mesma ação, com o custo de Energia do trabalho administrativo."""
    def check(player, now, bal, target):
        return _refusal(player, bal) or entry.check(player, now, bal, target)

    def execute(player_id, target):
        with transaction.atomic():
            with services.locked_player(player_id) as (player, _now, bal):
                refusal = _refusal(player, bal)
            result = refusal or entry.execute(player_id, target)
            if result.ok:
                with services.locked_player(player_id) as (player, _now, bal):
                    player.energy = q(player.energy - bal.energy_cost_administrative)
                result.detail["energy_spent"] = bal.energy_cost_administrative
            return result

    def preview(player, now, bal, target):
        return {**entry.preview(player, now, bal, target), "energy_cost": bal.energy_cost_administrative}

    d = entry.descriptor
    return replace(entry, check=check, execute=execute, preview=preview, descriptor=replace(d, requirements=("INSUFFICIENT_ENERGY", *d.requirements), cost=("energy", *d.cost)))
