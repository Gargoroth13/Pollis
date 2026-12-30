"""Comunicação no Action Registry (R-07): a mesma porta para pessoas e Bots."""
from __future__ import annotations

from players.registry import TARGET_PARAMS, ActionDescriptor, TargetSpec, register_action

from . import services as s


def register() -> None:
    for action_id, name, refusal, execute, codes, effect in (
            ("send_message", "Enviar mensagem", s.send_refusal, s.send, ("INVALID_PARAMS", "INVALID_TEXT", "CANNOT_MESSAGE_YOURSELF", "PLAYER_NOT_FOUND", "CANNOT_MESSAGE_PLAYER",
                                                                        "NOT_PART_OF_THE_NEGOTIATION", "TOO_MANY_MESSAGES", "WAIT_FOR_AN_ANSWER", "REPEATED_MESSAGE", "TOO_MANY_NEW_CONVERSATIONS"), "message_sent"),
            ("talk_requisition", "Conversar sobre uma requisição", s.talk_refusal, s.talk, ("INVALID_PARAMS", "INVALID_TEXT", "REQUISITION_NOT_OPEN", "CHOOSE_WHO_TO_ANSWER", "NOT_PART_OF_THE_NEGOTIATION", "TOO_MANY_MESSAGES",
                                                                                           "WAIT_FOR_AN_ANSWER", "REPEATED_MESSAGE"), "message_sent"),
            ("block_player", "Bloquear jogador", s.block_refusal, s.block, ("INVALID_PARAMS", "CANNOT_BLOCK_YOURSELF", "PLAYER_NOT_FOUND", "ALREADY_BLOCKED"), "player_blocked"),
            ("unblock_player", "Desbloquear jogador", s.unblock_refusal, s.unblock, ("INVALID_PARAMS", "NOT_BLOCKED"), "player_unblocked"),
            ("report_message", "Denunciar mensagem", s.report_refusal, s.report, ("INVALID_PARAMS", "INVALID_REASON", "MESSAGE_NOT_FOUND", "ALREADY_REPORTED"), "message_reported")):
        register_action(ActionDescriptor(id=action_id, name=name, requirements=codes, cost=(), target=TargetSpec(TARGET_PARAMS, required=True), effects=(effect,)),
                        check=lambda player, now, bal, target, fn=refusal: None if target is None else fn(player.pk, target, now), execute=execute, preview=lambda player, now, bal, target: {})
