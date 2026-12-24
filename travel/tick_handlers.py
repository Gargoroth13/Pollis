"""
Chegada da viagem no ciclo de 10 minutos de jogo do jogador (design/04 §22: processamento lazy por ciclos).

Conclui a viagem no primeiro ciclo em que `arrives_at <= tick.at`, para que ciclos POSTERIORES à chegada já
vejam o jogador no destino, em ordem. A chegada exata entre dois ciclos é tratada pelo hook de acesso
(travel.services.settle_arrivals). Os dois levam ao MESMO estado final.

A viagem ativa é consultada UMA vez por sessão travada (`services.active_journey`), não a cada ciclo.
"""
from core.ticks import register
from core.timeline import TickKind

from . import services


@register("player", TickKind.TEN_MINUTES, "travel_arrival", priority=20)
def _arrival(tick, ctx):
    services.settle_arrivals(ctx.player, tick.at)
