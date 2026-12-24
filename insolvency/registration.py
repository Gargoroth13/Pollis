"""
Ações da liquidação no Action Registry (design/25 F1/F2; 21 §20). Bots e jogadores usam o mesmo caminho.

  bid_liquidation   Dar lance num ativo de empresa falida   alvo = {"lot": id, "bidder": {"kind","id"}, "amount_cents": n}
"""
from __future__ import annotations

from players.registry import TARGET_PARAMS, ActionDescriptor, TargetSpec, register_action

from . import services

BID_ID = "bid_liquidation"


def register() -> None:
    register_action(
        ActionDescriptor(
            id=BID_ID, name="Dar lance em ativo de empresa falida",
            requirements=("INVALID_PARAMS", "INVALID_PARTY", "NOT_PARTY_REPRESENTATIVE", "NOT_OWNER", "COMPANY_NOT_FOUND", "LIQUIDATION_LOT_NOT_FOUND",
                          "LIQUIDATION_LOT_CLOSED", "FORMER_OWNER_CANNOT_BUY", "BUYER_MUST_BE_COMPANY", "NO_VALID_USE", "STOCK_FULL", "ALREADY_TOP_BIDDER",
                          "BID_TOO_LOW", "INSUFFICIENT_FUNDS"),
            cost=("money",), target=TargetSpec(TARGET_PARAMS, required=True), effects=("liquidation_bid_placed",)),
        check=lambda player, now, bal, target: None if target is None else services.bid_refusal(player.pk, target, now),
        execute=services.bid, preview=lambda player, now, bal, target: {})
