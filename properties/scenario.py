"""
Residência de um ocupante inicial de cargo (21, "Cenário inicial": "ocupantes iniciais de cargos políticos, com residências, por contas reais"). É ferramenta do
CENÁRIO, nunca ação de jogador: transfere um lote residencial vago do Governo, sem preço, com um imóvel de baixa densidade simples (QoL neutro, 1 unidade), e
define a residência ativa. Tudo fica no histórico de títulos com o motivo `scenario` e o nome do cenário.
"""
from __future__ import annotations

from typing import Any

from django.db import transaction

from core import clock as game_clock
from geography.constants import Category
from geography.models import City, Lot
from players.models import Player
from players.services import ActionResult

from . import housing, params
from .common import positive, refuse
from .constants import OwnerKind, TitleReason
from .models import ActiveResidence, Auction, Building, LotTitle, TitleEvent
from geography.constants import Occupation
from .services import _record_title

KIND = "low_density_simple"


def grant_residence(player_id: Any, city_id: Any, *, scenario: str) -> ActionResult:
    """Recusas: SCENARIO_REQUIRED, PLAYER_NOT_FOUND, CITY_NOT_FOUND, ALREADY_HAS_RESIDENCE, NO_FREE_LOT."""
    if not scenario:
        return refuse("SCENARIO_REQUIRED")
    if not positive(player_id) or not Player.objects.filter(pk=player_id).exists():
        return refuse("PLAYER_NOT_FOUND", player=repr(player_id)[:40])
    if not positive(city_id) or not City.objects.filter(pk=city_id).exists():
        return refuse("CITY_NOT_FOUND", city=repr(city_id)[:40])
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=player_id))
        if ActiveResidence.objects.filter(player_id=player_id).exists():
            return refuse("ALREADY_HAS_RESIDENCE", player=player_id)
        free = (Lot.objects.select_for_update().filter(neighborhood__city_id=city_id, category=Category.RESIDENTIAL.value, occupation=Occupation.EMPTY.value)
                .exclude(pk__in=TitleEvent.objects.values("lot_id")).exclude(pk__in=LotTitle.objects.values("lot_id"))
                .exclude(pk__in=Auction.objects.filter(status="open").values("lot_id")).order_by("pk").first())
        if free is None:
            return refuse("NO_FREE_LOT", city=city_id)
        now, kind = game_clock.now(), params.BUILDING_TYPES[KIND]
        _record_title(free, OwnerKind.PLAYER, player_id, TitleReason.SCENARIO, 0, f"scenario:{scenario}:lot:{free.pk}", "scenario", scenario, now)
        building = Building.objects.create(lot_id=free.pk, kind=kind.key, family=kind.family.value, level=kind.level, units=kind.units, qol_bonus=kind.qol_bonus, completed_at=now)
        housing.create_units(building)
        Lot.objects.filter(pk=free.pk).update(occupation=Occupation.OCCUPIED.value)
        unit = building.unit_rows.get(index=1)
        ActiveResidence.objects.create(player_id=player_id, unit=unit, since=now)
        return ActionResult(True, "OK", {"lot": free.pk, "unit": unit.pk, "city": city_id})
