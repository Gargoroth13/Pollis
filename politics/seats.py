"""
Sedes dos governos e presença física (D-15 do GD, 2026-12-24; `10` §"Locais institucionais": a Sede do Governo na capital e uma Prefeitura por cidade, em lotes que já existem).

  Presidente e Deputado → Sede do Governo, na capital do país     Governador → sede do Estado, na capital dele     Prefeito → Prefeitura da cidade

Uma sede é um lote institucional do Governo, escolhido uma vez (o primeiro livre da cidade; se não houver, um que o governo já usa ali) e guardado. Quem se candidata precisa estar NELE: em viagem ainda não chegou.
A capital do país não está definida no design: aqui é a capital do primeiro Estado, a mesma onde o cenário já dá residência ao Presidente (P-06).
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from django.db import transaction

from budget.constants import Level
from core import clock as game_clock
from geography.constants import Category
from geography.models import City, Lot, State
from players.models import Player
from travel import services as travel

from .constants import Office
from .models import GovernmentSeat

LEVEL_OF = {Office.PRESIDENT: Level.UNION, Office.DEPUTY: Level.UNION, Office.GOVERNOR: Level.STATE, Office.MAYOR: Level.MUNICIPALITY}


def national_capital() -> Optional[int]:
    return State.objects.order_by("pk").values_list("capital_id", flat=True).first()


def _city(level: Level, territory: int) -> Optional[int]:
    if level is Level.UNION:
        return national_capital()
    return State.objects.filter(pk=territory).values_list("capital_id", flat=True).first() if level is Level.STATE else territory


def seat_of(office: Office, territory: int) -> Optional[int]:
    """O lote da sede do governo daquele cargo; None se a cidade não tem lote institucional livre (o cenário precisa acusar, não inventar outro lugar)."""
    level = LEVEL_OF[Office(office)]
    return lot_of(level, 0 if level is Level.UNION else territory)


def lot_of(level: Level, territory: int) -> Optional[int]:
    row = GovernmentSeat.objects.filter(level=level.value, territory=territory).values_list("lot_id", flat=True).first()
    return row if row is not None else _designate(level, territory)


@transaction.atomic
def _designate(level: Level, territory: int) -> Optional[int]:
    city = _city(level, territory)
    list(City.objects.select_for_update().filter(pk=city))                                  # duas primeiras consultas ao mesmo tempo escolhem o mesmo lote
    row = GovernmentSeat.objects.filter(level=level.value, territory=territory).first()
    if row is not None:
        return row.lot_id
    lot = (Lot.objects.filter(neighborhood__city_id=city, category=Category.INSTITUTIONAL.value, occupation="empty", government_seats__isnull=True, title__isnull=True, barracks__isnull=True)
           .order_by("neighborhood_id", "index").first())
    if lot is None:                                                                          # cidade pequena: os governos dividem o prédio que há
        shared = GovernmentSeat.objects.filter(lot__neighborhood__city_id=city).order_by("pk").values_list("lot_id", flat=True).first()
        lot = (Lot.objects.filter(pk=shared).first() if shared is not None
               else Lot.objects.filter(neighborhood__city_id=city, category=Category.INSTITUTIONAL.value, title__isnull=True).order_by("neighborhood_id", "index").first())
        if lot is None:
            return None
    GovernmentSeat.objects.create(level=level.value, territory=territory, lot=lot, since=game_clock.now())
    return lot.pk


def ensure_all() -> int:
    """Escolhe todas as sedes de uma vez (cenário). Devolve quantas existem."""
    for level, territories in ((Level.UNION, [0]), (Level.STATE, State.objects.order_by("pk").values_list("pk", flat=True)), (Level.MUNICIPALITY, City.objects.order_by("pk").values_list("pk", flat=True))):
        for t in list(territories):
            lot_of(level, t)
    return GovernmentSeat.objects.count()


def presence(player_id: int, office: Office, territory: int, now: int) -> Dict[str, Any]:
    """{"ok", "seat", "here", "traveling"}: está fisicamente na sede correspondente ao cargo?"""
    seat = seat_of(office, territory)
    journey = travel.active_journey(Player(pk=player_id))
    here, traveling = travel.lot_of(player_id), journey is not None and journey.arrives_at > now
    if journey is not None and not traveling:                                 # chegou, e o próximo acesso só vai registrar isso
        here = journey.destination
    return {"ok": seat is not None and here.pk == seat and not traveling, "seat": seat, "here": here.pk, "traveling": traveling}
