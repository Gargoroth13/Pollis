"""
Action Masking (21 §21.21) sobre o Action Registry COMPARTILHADO (21 §21.20, CLAUDE.md §5.4): a máscara é a disponibilidade GERAL que o próprio registro
informa ao jogador; o Bot não tem catálogo de ações próprio. A máscara não remove regras: a execução revalida tudo.
"""
from __future__ import annotations

from typing import Dict

from players import registry, services as players


def action_mask(player_id: int) -> Dict[str, Dict[str, object]]:
    """{ação: {"available": 0|1, "target_required": bool, "code": str}} em ordem estável de id."""
    with players.locked_player(player_id) as (player, now, bal):
        return mask_of(player, now, bal)


def mask_of(player, now: int, bal) -> Dict[str, Dict[str, object]]:
    """A máscara de um jogador JÁ travado e processado até `now`."""
    return {a: {"available": int(ok), "target_required": target, "code": code} for a, (ok, target, code) in registry.availability_codes(player, now, bal).items()}
