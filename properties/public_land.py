"""
Leilão de terreno público aberto pelo Prefeito (D-06, alternativa C; GD 2026-12-24).

Decidido: o Prefeito determina a abertura, no próprio Município; o lance mínimo vem de avaliação objetiva e auditável (`valuation.value_of`), que ele não escolhe; o processo é o leilão público de
sempre (10 §4), igual para todos; não há oferta periódica automática. O leilão guarda quem abriu, a avaliação inteira e se quem venceu tinha ligação com o Prefeito.

Pendente (P-05): os números da avaliação ainda não foram aprovados para VENDER patrimônio público, nem a regra para participantes ligados ao governante. Enquanto isso o parâmetro experimental
`properties.mayor_auctions` é None e a ação é recusada (`PUBLIC_SALE_RULES_PENDING`). Num ensaio: {"related_bidders": "disclose" | "refuse"}.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from django.db import transaction

from budget.authority import authority_refusal, holder_of
from budget.constants import Level
from companies.related import controllers
from core import clock as game_clock, experimental
from geography.models import Lot
from players.models import Player
from players.services import ActionResult

from . import services, valuation
from .common import refuse
from .constants import AuctionStatus, OwnerKind
from .models import Auction, PublicAuction

PARAM = "properties.mayor_auctions"
KEYS = frozenset({"lot"})
RELATED = ("disclose", "refuse")


def _parse(value: Any) -> Dict[str, Any]:
    v = experimental.table(value)
    if set(v) != {"related_bidders"} or v["related_bidders"] not in RELATED:
        raise ValueError("properties.mayor_auctions = {related_bidders: disclose|refuse}")
    return v


experimental.declare(PARAM, _parse, "liga os leilões abertos pelo Prefeito e diz o que fazer com lances de quem é ligado a ele", "10 complemento D-06; pendência P-05")


def refusal(actor_id: Any, target: Any, now: Optional[int] = None) -> Optional[ActionResult]:
    if not isinstance(target, dict) or set(target) != KEYS or not isinstance(target["lot"], int) or isinstance(target["lot"], bool) or not 0 < target["lot"] < 2 ** 63:
        return refuse("INVALID_PARAMS", expected=sorted(KEYS))
    if experimental.value(PARAM) is None:
        return refuse("PUBLIC_SALE_RULES_PENDING", why="a avaliação que define o lance mínimo ainda não foi aprovada para a venda de terreno público (P-05)")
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


def _linked(row: PublicAuction, kind: str, entity_id: int) -> bool:
    """O participante é (ou é empresa de) quem abriu o leilão ou de quem é o Prefeito agora?"""
    rulers = {row.opened_by_id, holder_of(Level.MUNICIPALITY, row.city_id)} - {None}
    return controllers([(kind, entity_id)]).get((kind, entity_id)) in rulers


def bid_restriction(auction_id: int, kind: Any, entity_id: int) -> Optional[ActionResult]:
    rule = experimental.value(PARAM)
    row = PublicAuction.objects.filter(auction_id=auction_id).first() if rule is not None and rule["related_bidders"] == "refuse" else None
    if row is None or not _linked(row, OwnerKind(kind).value, entity_id):
        return None
    return refuse("BIDDER_LINKED_TO_RULER", auction=auction_id)


def record_winners() -> None:
    """Depois de encerrados: marca, para sempre e em público, se quem arrematou tinha ligação com o governante."""
    for row in PublicAuction.objects.select_related("auction").filter(winner_linked__isnull=True).exclude(auction__status=AuctionStatus.OPEN.value):
        a = row.auction
        PublicAuction.objects.filter(pk=row.pk).update(winner_linked=False if a.top_bidder_id is None else _linked(row, a.top_bidder_kind, a.top_bidder_id))


def listing(limit: int = 100) -> List[Dict[str, Any]]:
    rows = PublicAuction.objects.select_related("auction", "city", "opened_by__user").order_by("-pk")[:limit]
    return [{"auction": r.auction_id, "lot": r.auction.lot_id, "city": r.city.name, "opened_by": r.opened_by.user.username, "valuation_cents": r.valuation_cents, "source": r.source,
             "status": r.auction.status, "top_bid_cents": r.auction.top_bid_cents, "winner_linked": r.winner_linked, "ends_at": r.auction.ends_at} for r in rows]
