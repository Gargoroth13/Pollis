"""
Ações militares no Action Registry (design/19; 21 §20). Bots e jogadores usam o mesmo caminho.

  set_army_vacancies  Abrir vagas no Exército (Presidente)   alvo = {"barracks": id, "quantity": n}
  enlist              Alistar-se                              alvo = {"barracks": id}
  leave_army          Deixar o Exército                       sem alvo
  appoint_officer     Nomear Marechal/General/Capitão         alvo = {"player": id, "rank": "marshal|general|captain"}
  found_militia       Fundar milícia                          alvo = {"name": texto}          (recusada até haver custo: D-07)
  request_militia     Pedir para entrar                       alvo = {"militia": id}
  decide_militia_request  Aprovar ou recusar (líder)          alvo = {"request": id, "approve": bool}
  leave_militia       Sair da milícia                         sem alvo
  lead_militia        Remover, designar sucessor, transferir  alvo = {"player": id, "act": "remove|successor|transfer"}
  set_militia_anonymity  Ocultar ou mostrar a composição      alvo = {"anonymous": bool}
  donate_militia      Doar ao banco da milícia                alvo = {"militia": id, "amount_cents": n}
"""
from __future__ import annotations

from players.registry import TARGET_PARAMS, ActionDescriptor, TargetSpec, register_action

from . import services as s

_TARGET = TargetSpec(TARGET_PARAMS, required=True)


def register() -> None:
    for action_id, name, refusal, execute, codes, cost, effect in (
            ("set_army_vacancies", "Abrir vagas no Exército", s.vacancies_refusal, s.set_vacancies, ("INVALID_PARAMS", "NOT_PRESIDENT", "BARRACKS_NOT_FOUND", "BUDGET_CAPACITY_EXCEEDED"), (), "vacancies_set"),
            ("enlist", "Alistar-se no Exército", s.enlist_refusal, s.enlist,
             ("INVALID_PARAMS", "BARRACKS_NOT_FOUND", "ALREADY_ENLISTED", "HAS_JOB", "OWNS_COMPANY", "HOLDS_POLITICAL_OFFICE", "NO_VACANCY"), (), "enlisted"),
            ("appoint_officer", "Nomear oficial", s.appoint_refusal, s.appoint,
             ("INVALID_PARAMS", "NOT_PRESIDENT", "NOT_MARSHAL", "NOT_GENERAL", "NOT_A_SOLDIER", "OUTSIDE_COMMAND", "NOT_A_PROMOTION", "POST_TAKEN"), (), "officer_appointed"),
            ("found_militia", "Fundar milícia", s.found_refusal, s.found_militia,
             ("INVALID_PARAMS", "PARAM_UNSPECIFIED", "ALREADY_IN_A_MILITIA", "NAME_TAKEN", "INSUFFICIENT_FUNDS"), ("money",), "militia_founded"),
            ("request_militia", "Pedir para entrar numa milícia", s.request_refusal, s.request_join,
             ("INVALID_PARAMS", "MILITIA_NOT_FOUND", "MILITIA_DORMANT", "ALREADY_IN_A_MILITIA", "ALREADY_REQUESTED"), (), "join_requested"),
            ("decide_militia_request", "Decidir pedido de entrada", s.decide_refusal, s.decide_request,
             ("INVALID_PARAMS", "NOT_LEADER", "REQUEST_NOT_FOUND", "ALREADY_IN_A_MILITIA", "MILITIA_FULL"), (), "join_decided"),
            ("lead_militia", "Administrar membros da milícia", s.lead_refusal, s.lead,
             ("INVALID_PARAMS", "NOT_LEADER", "SAME_PLAYER", "NOT_A_MEMBER", "ALREADY_SUCCESSOR"), (), "militia_led"),
            ("set_militia_anonymity", "Ocultar ou mostrar os membros da milícia", s.anonymity_refusal, s.set_anonymity, ("INVALID_PARAMS", "NOT_LEADER", "NO_CHANGE"), (), "anonymity_set"),
            ("donate_militia", "Doar ao banco de uma milícia", s.donate_refusal, s.donate, ("INVALID_PARAMS", "MILITIA_NOT_FOUND", "INSUFFICIENT_FUNDS"), ("money",), "donated")):
        register_action(ActionDescriptor(id=action_id, name=name, requirements=codes, cost=cost, target=_TARGET, effects=(effect,)),
                        check=lambda player, now, bal, target, fn=refusal: None if target is None else fn(player.pk, target, now),
                        execute=execute, preview=lambda player, now, bal, target: {})
    for action_id, name, refusal, execute, code, effect in (
            ("leave_army", "Deixar o Exército", s.leave_refusal, s.leave_army, "NOT_A_SOLDIER", "discharged"),
            ("leave_militia", "Sair da milícia", s.leave_militia_refusal, s.leave_militia, "NOT_A_MEMBER", "militia_left")):
        register_action(ActionDescriptor(id=action_id, name=name, requirements=(code,), cost=(), effects=(effect,)),
                        check=lambda player, now, bal, target, fn=refusal: fn(player.pk), execute=lambda player_id, target, fn=execute: fn(player_id),
                        preview=lambda player, now, bal, target: {})
