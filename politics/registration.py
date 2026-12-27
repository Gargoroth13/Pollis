"""
Ações da Política no Action Registry (design/06; 21 §20). Bots e jogadores usam o mesmo caminho; as recusas são as mesmas da execução.

  register_candidacy  Candidatar-se a cargo público   alvo = {"election": id}
  vote                Votar                           alvo = {"election": id, "candidate": jogador}
  name_substitute     Indicar substituto              alvo = {"player": id | null}
  resign_office       Renunciar ao cargo              sem alvo
"""
from __future__ import annotations

from players.registry import TARGET_PARAMS, ActionDescriptor, TargetSpec, register_action

from . import provisional, services

_TARGET = TargetSpec(TARGET_PARAMS, required=True)


def register() -> None:
    for action_id, name, refusal, execute, codes, effect in (
            ("register_candidacy", "Candidatar-se a cargo público", services.candidacy_refusal, services.register_candidacy,
             ("INVALID_PARAMS", "ELECTION_NOT_FOUND", "REGISTRATION_CLOSED", "ALREADY_CANDIDATE", "NOT_ELIGIBLE", "NOT_AT_GOVERNMENT_SEAT"), "candidacy_registered"),
            ("vote", "Votar", services.vote_refusal, services.vote,
             ("INVALID_PARAMS", "ELECTION_NOT_FOUND", "VOTING_CLOSED", "NOT_A_VOTER_HERE", "ALREADY_VOTED", "CANDIDATE_NOT_FOUND"), "vote_cast"),
            ("choose_provisional_president", "Escolher o Presidente provisório (Deputado)", provisional.choice_refusal, provisional.choose,
             ("INVALID_PARAMS", "NO_PROVISIONAL_CHOICE", "NOT_DEPUTY", "ALREADY_VOTED", "CANDIDATE_NOT_FOUND"), "provisional_vote_cast"),
            ("name_substitute", "Indicar substituto", services.substitute_refusal, services.name_substitute,
             ("INVALID_PARAMS", "NO_OFFICE", "NO_SUBSTITUTE_NAMED", "INVALID_SUBSTITUTE", "ALREADY_SUBSTITUTE", "SUBSTITUTE_NOT_ELIGIBLE"), "substitute_named")):
        register_action(ActionDescriptor(id=action_id, name=name, requirements=codes, cost=(), target=_TARGET, effects=(effect,)),
                        check=lambda player, now, bal, target, fn=refusal: None if target is None else fn(player.pk, target, now),
                        execute=execute, preview=lambda player, now, bal, target: {})
    register_action(ActionDescriptor(id="resign_office", name="Renunciar ao cargo político", requirements=("NO_OFFICE",), cost=(), effects=("office_resigned",)),
                    check=lambda player, now, bal, target: services.resign_refusal(player.pk), execute=lambda player_id, target: services.resign(player_id),
                    preview=lambda player, now, bal, target: {})
