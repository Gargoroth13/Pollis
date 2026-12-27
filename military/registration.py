"""
Ações militares no Action Registry (design/19; 21 §20). Bots e jogadores usam o mesmo caminho.

  set_army_vacancies  Abrir vagas no Exército (Presidente)   alvo = {"barracks": id, "quantity": n}
  enlist              Alistar-se                              alvo = {"barracks": id}
  leave_army          Deixar o Exército                       sem alvo
  appoint_officer     Nomear Marechal/General/Capitão         alvo = {"player": id, "rank": "marshal|general|captain"}
  found_militia       Fundar milícia                          alvo = {"name": texto}
  request_militia     Pedir para entrar                       alvo = {"militia": id}
  decide_militia_request  Aprovar ou recusar (líder)          alvo = {"request": id, "approve": bool}
  leave_militia       Sair da milícia                         sem alvo
  lead_militia        Remover, designar sucessor, transferir  alvo = {"player": id, "act": "remove|successor|transfer"}
  set_militia_anonymity  Ocultar ou mostrar a composição      alvo = {"anonymous": bool}
  donate_militia      Doar ao banco da milícia                alvo = {"militia": id, "amount_cents": n}
  upgrade_militia     Melhorar Sede, Arsenal ou Logística     alvo = {"facility": "hq|arsenal|logistics"}
  militia_produce     Produzir para a milícia                 alvo = {"product": chave}
  open_requisition    Abrir Requisição Especial (líder)       alvo = {"product": chave, "quantity": n, "unit_price_cents": n}
  cancel_requisition  Cancelar a requisição aberta            alvo = {"requisition": id}
  fill_requisition    Atender a requisição (empresa)          alvo = {"requisition": id, "company": id}
  train               Treinar (militar)                       sem alvo
  declare_operation   Declarar uma ação (líder)               alvo = {"city": id, "kind": "peaceful|violent", "seat": bool}
  join_operation      Participar da ação da sua milícia       alvo = {"operation": id}
  leave_operation     Abandonar a ação                        sem alvo
  withdraw_operation  Encerrar a ação (líder)                 sem alvo
  mobilize_soldiers   Mobilizar militares (oficial)           alvo = {"operation": id, "quantity": n}
  request_reinforcements  Pedir reforço ao superior           alvo = {"operation": id}
"""
from __future__ import annotations

from players.registry import TARGET_PARAMS, ActionDescriptor, TargetSpec, register_action

from . import formulas, operations as o, services as s, supply

_TARGET = TargetSpec(TARGET_PARAMS, required=True)


def register() -> None:
    for action_id, name, refusal, execute, codes, cost, effect in (
            ("set_army_vacancies", "Abrir vagas no Exército", s.vacancies_refusal, s.set_vacancies, ("INVALID_PARAMS", "NOT_PRESIDENT", "BARRACKS_NOT_FOUND", "BUDGET_CAPACITY_EXCEEDED"), (), "vacancies_set"),
            ("enlist", "Alistar-se no Exército", s.enlist_refusal, s.enlist,
             ("INVALID_PARAMS", "BARRACKS_NOT_FOUND", "ALREADY_ENLISTED", "HAS_JOB", "OWNS_COMPANY", "HOLDS_POLITICAL_OFFICE", "NO_VACANCY"), (), "enlisted"),
            ("appoint_officer", "Nomear oficial", s.appoint_refusal, s.appoint,
             ("INVALID_PARAMS", "NOT_PRESIDENT", "NOT_MARSHAL", "NOT_GENERAL", "NOT_A_SOLDIER", "OUTSIDE_COMMAND", "NOT_A_PROMOTION", "POST_TAKEN"), (), "officer_appointed"),
            ("found_militia", "Fundar milícia", s.found_refusal, s.found_militia,
             ("INVALID_PARAMS", "ALREADY_IN_A_MILITIA", "NAME_TAKEN", "INSUFFICIENT_FUNDS"), ("money",), "militia_founded"),
            ("request_militia", "Pedir para entrar numa milícia", s.request_refusal, s.request_join,
             ("INVALID_PARAMS", "MILITIA_NOT_FOUND", "MILITIA_DORMANT", "ALREADY_IN_A_MILITIA", "ALREADY_REQUESTED"), (), "join_requested"),
            ("decide_militia_request", "Decidir pedido de entrada", s.decide_refusal, s.decide_request,
             ("INVALID_PARAMS", "NOT_LEADER", "REQUEST_NOT_FOUND", "ALREADY_IN_A_MILITIA", "MILITIA_FULL"), (), "join_decided"),
            ("lead_militia", "Administrar membros da milícia", s.lead_refusal, s.lead,
             ("INVALID_PARAMS", "NOT_LEADER", "SAME_PLAYER", "NOT_A_MEMBER", "ALREADY_SUCCESSOR"), (), "militia_led"),
            ("set_militia_anonymity", "Ocultar ou mostrar os membros da milícia", s.anonymity_refusal, s.set_anonymity, ("INVALID_PARAMS", "NOT_LEADER", "NO_CHANGE"), (), "anonymity_set"),
            ("donate_militia", "Doar ao banco de uma milícia", s.donate_refusal, s.donate, ("INVALID_PARAMS", "MILITIA_NOT_FOUND", "INSUFFICIENT_FUNDS"), ("money",), "donated"),
            ("upgrade_militia", "Melhorar a milícia", supply.upgrade_refusal, supply.upgrade, ("INVALID_PARAMS", "NOT_LEADER", "MAX_LEVEL", "INSUFFICIENT_FUNDS"), (), "militia_upgraded"),
            ("open_requisition", "Abrir Requisição Especial", supply.open_refusal, supply.open_requisition,
             ("INVALID_PARAMS", "NOT_LEADER", "NO_VALID_USE", "PRICE_OUTSIDE_LIMITS", "ARSENAL_FULL", "INSUFFICIENT_FUNDS"), (), "requisition_opened"),
            ("cancel_requisition", "Cancelar Requisição Especial", supply.cancel_refusal, supply.cancel_requisition, ("INVALID_PARAMS", "NOT_LEADER", "REQUISITION_NOT_OPEN"), (), "requisition_cancelled"),
            ("fill_requisition", "Atender uma Requisição Especial", supply.fill_refusal, supply.fill_requisition,
             ("INVALID_PARAMS", "COMPANY_NOT_FOUND", "NOT_OWNER", "PERMISSION_NOT_GRANTED", "COMPANY_TYPE_CANNOT_SUPPLY", "REQUISITION_NOT_OPEN", "CONFLICT_OF_INTEREST", "INSUFFICIENT_STOCK"), (), "requisition_filled"),
            ("declare_operation", "Declarar uma ação da milícia", o.declare_refusal, o.declare,
             ("INVALID_PARAMS", "NOT_LEADER", "CITY_NOT_FOUND", "NOT_THE_CAPITAL", "MILITIA_RESTING", "ALREADY_IN_OPERATION", "CITY_UNDER_OPERATION", "NO_SEAT_IN_CITY"), (), "operation_declared"),
            ("join_operation", "Participar da ação", o.join_refusal, o.join,
             ("INVALID_PARAMS", "OPERATION_NOT_ACTIVE", "NOT_A_MEMBER", "ALREADY_IN_OPERATION", "HOSPITALIZED", "ALREADY_TRAVELING", "INSUFFICIENT_FUNDS"), ("money",), "operation_joined"),
            ("mobilize_soldiers", "Mobilizar militares", o.mobilize_refusal, o.mobilize, ("INVALID_PARAMS", "OPERATION_NOT_ACTIVE", "OUTSIDE_COMMAND", "NOT_ENOUGH_SOLDIERS"), (), "soldiers_mobilized"),
            ("request_reinforcements", "Pedir reforço", o.reinforce_refusal, o.reinforce, ("INVALID_PARAMS", "OPERATION_NOT_ACTIVE", "OUTSIDE_COMMAND", "ALREADY_REQUESTED"), (), "reinforcements_requested")):
        register_action(ActionDescriptor(id=action_id, name=name, requirements=codes, cost=cost, target=_TARGET, effects=(effect,)),
                        check=lambda player, now, bal, target, fn=refusal: None if target is None else fn(player.pk, target, now),
                        execute=execute, preview=lambda player, now, bal, target: {})
    effort = ("HOSPITALIZED", "HEALTH_CRITICAL", "BURNOUT_ACTIVE", "IN_OPERATION", "TRAVELING", "INSUFFICIENT_ENERGY")
    register_action(ActionDescriptor(id="militia_produce", name="Produzir para a milícia", requirements=("INVALID_PARAMS", "NOT_A_MEMBER", "MISSING_INPUTS", *effort), cost=("energy", "burnout"), target=_TARGET,
                                     effects=("skill", "specialization", "militia_inventory")),
                    check=lambda player, now, bal, target: None if target is None else supply.produce_refusal(player, now, bal, target), execute=supply.produce,
                    preview=lambda player, now, bal, target: {"per_work": supply.output_of(player.pk, target["product"])} if isinstance(target, dict) and target.get("product") in supply.RECIPES else {})
    register_action(ActionDescriptor(id="train", name="Treinar", requirements=("NOT_A_SOLDIER", *effort), cost=("energy", "burnout"), effects=("skill", "specialization")),
                    check=lambda player, now, bal, target: supply.training_refusal(player, now, bal), execute=lambda player_id, target: supply.train(player_id),
                    preview=lambda player, now, bal, target: {} if s.soldier_of(player.pk) is None else {"efficiency": formulas.training_efficiency(supply.investment_per_soldier(now))})
    for action_id, name, refusal, execute, codes, effect in (
            ("leave_army", "Deixar o Exército", s.leave_refusal, s.leave_army, ("NOT_A_SOLDIER", "IN_OPERATION"), "discharged"),
            ("leave_operation", "Abandonar a ação", o.quit_refusal, o.quit_operation, ("NOT_IN_OPERATION", "UNDER_ORDERS"), "operation_left"),
            ("withdraw_operation", "Encerrar a ação da milícia", o.withdraw_refusal, o.withdraw, ("NOT_LEADER", "OPERATION_NOT_ACTIVE"), "operation_withdrawn"),
            ("leave_militia", "Sair da milícia", s.leave_militia_refusal, s.leave_militia, ("NOT_A_MEMBER",), "militia_left")):
        register_action(ActionDescriptor(id=action_id, name=name, requirements=codes, cost=(), effects=(effect,)),
                        check=lambda player, now, bal, target, fn=refusal: fn(player.pk), execute=lambda player_id, target, fn=execute: fn(player_id),
                        preview=lambda player, now, bal, target: {})
