"""
Leilão de terreno público aberto pelo Prefeito (D-06, alternativa C; GD 2026-12-24).

Decidido: o Prefeito determina a abertura, no próprio Município; o lance mínimo vem de avaliação objetiva e auditável (`valuation.value_of`), que ele não escolhe; o processo é o leilão público de
sempre (10 §4), igual para todos; não há oferta periódica automática. O leilão guarda quem abriu, a avaliação inteira e se quem venceu tinha ligação com o Prefeito.

Participantes (P-05, mandato do GD de 2026-12-27): o governante responsável (quem abriu o leilão ou quem é o Prefeito agora) não dá lance, nem por empresa de que é Dono: seria em benefício próprio.
Outras partes ligadas a ele (quem trabalha em empresa dele) participam como qualquer um, e o resultado registra a ligação em público. A avaliação usa os números provisórios de `params.VALUATION_*`.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from django.db import transaction

from budget.authority import authority_refusal, holder_of
from budget.constants import Level
from companies.constants import PositionKind, PositionStatus
from companies.models import Position
from companies.related import controllers
from core import clock as game_clock
from geography.models import Lot
from players.models import Player
from players.services import ActionResult

from . import services, valuation
from .common import refuse
from .constants import AuctionStatus, OwnerKind
from .models import Auction, PublicAuction

KEYS = frozenset({"lot"})

def refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != KEYS or not isinstance(target["lot"], int) or isinstance(target["lot"], bool) or not 0 < target["lot"] < 2 ** 63:
        return refuse("INVALID_PARAMS", expected=sorted(KEYS))
    lot = Lot.objects.select_related("neighborhood").filter(pk=target["lot"]).first()
    if lot is None:
        return refuse("LOT_NOT_FOUND", lot=target["lot"])
    problem = authority_refusal(actor_id, Level.MUNICIPALITY, lot.neighborhood.city_id)                # só no próprio Município
    if problem is not None:
        return problem
    if lot.government_seats.exists() or lot.public_works.filter(status__in=("open", "building")).exists():
        return refuse("LOT_RESERVED", lot=lot.pk)
    return services.open_auction_refusal(lot.pk, 1)


def open_public_auction(actor_id: Any, target: Any) -> ActionResult:
    with transaction.atomic():
        list(Player.objects.select_for_update().filter(pk=actor_id))
        if isinstance(target, dict) and isinstance(target.get("lot"), int):
            list(Lot.objects.select_for_update().filter(pk=target["lot"]))
        problem = refusal(actor_id, target)
        if problem is not None:
            return problem
        now = game_clock.now()
        cents, source, why = valuation.value_of(target["lot"], now)
        opened = services.open_auction(target["lot"], cents, at=now)
        if not opened.ok:
            return opened
        PublicAuction.objects.create(auction_id=opened.detail["auction"], city_id=Lot.objects.values_list("neighborhood__city_id", flat=True).get(pk=target["lot"]), opened_by_id=actor_id,
                                     valuation_cents=cents, source=source, explained=why)
        return ActionResult(True, "OK", {**opened.detail, "valuation": why, "source": source})


def _rulers(row: PublicAuction) -> set:
    return {row.opened_by_id, holder_of(Level.MUNICIPALITY, row.city_id)} - {None}


def _own_benefit(row: PublicAuction, kind: str, entity_id: int) -> bool:
    """O participante é o governante responsável, ou empresa dele?"""
    return controllers([(kind, entity_id)]).get((kind, entity_id)) in _rulers(row)


def _linked(row: PublicAuction, kind: str, entity_id: int) -> bool:
    """Ligação a divulgar: o próprio, empresa dele, ou quem (o jogador, ou o Dono da empresa) trabalha numa empresa dele."""
    rulers, who = _rulers(row), controllers([(kind, entity_id)]).get((kind, entity_id))
    if who is None or who in rulers:
        return who in rulers
    owned = Position.objects.filter(kind=PositionKind.OWNER.value, holder_id__in=rulers).values("company_id")
    return Position.objects.filter(company_id__in=owned, holder_id=who, status=PositionStatus.FILLED.value).exists()


def bid_restriction(auction_id: int, kind: Any, entity_id: int) -> Optional[ActionResult]:
    row = PublicAuction.objects.filter(auction_id=auction_id).first()
    return refuse("BIDDER_LINKED_TO_RULER", auction=auction_id) if row is not None and _own_benefit(row, OwnerKind(kind).value, entity_id) else None


def record_winners() -> None:
    """Depois de encerrados: marca, para sempre e em público, se quem arrematou tinha ligação com o governante."""
    for row in PublicAuction.objects.select_related("auction").filter(winner_linked__isnull=True).exclude(auction__status=AuctionStatus.OPEN.value):
        a = row.auction
        PublicAuction.objects.filter(pk=row.pk).update(winner_linked=False if a.top_bidder_id is None else _linked(row, a.top_bidder_kind, a.top_bidder_id))


def listing(limit: int = 100) -> List[Dict[str, Any]]:
    rows = PublicAuction.objects.select_related("auction", "city", "opened_by__user").order_by("-pk")[:limit]
    return [{"auction": r.auction_id, "lot": r.auction.lot_id, "city": r.city.name, "opened_by": r.opened_by.user.username, "valuation_cents": r.valuation_cents, "source": r.source,
             "status": r.auction.status, "top_bid_cents": r.auction.top_bid_cents, "winner_linked": r.winner_linked, "ends_at": r.auction.ends_at} for r in rows]
