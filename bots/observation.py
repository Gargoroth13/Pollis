"""
O que o Bot PODE saber (21 §21.17): somente o que o jogador veria pela interface normal. A observação é construída aqui, a partir dos MESMOS serviços do
jogador, e é a única entrada de estado da política. Nada de Admin/Dev, de reward futuro, de seeds, de outros jogadores privados ou do estado futuro entra
aqui. `ALLOWED_KEYS` é conferido por teste. Tudo abaixo é "Informação própria" do 21 §21.17.
"""
from __future__ import annotations

from itertools import chain
from typing import Any, Dict

from django.db.models import Q

from companies import finance
from companies.constants import CompanyStatus, PositionKind, PositionStatus
from companies.models import Position
from contracts.models import Contract
from core import clock as game_clock
from core.readscope import nested_scope
from inventory import basket
from inventory.models import InventoryItem
from ledger import services as ledger
from ledger.constants import AccountKind
from military.constants import Rank
from military.services import membership_of, soldier_of
from players import services as player_services
from players.models import Player
from politics import rules as politics
from properties.models import LotTitle
from rankings.live import net_worth_of
from schools.services import current_enrollment
from skills.services import get_levels
from core.prepared import prepared
from companies.jobs import current_job
from hospital import policy as hospital

from . import business, masking, purpose

ALLOWED_KEYS = frozenset({"at", "energy", "health", "nutrition", "burnout", "burnout_active", "health_critical", "hospitalized", "qol_current",
                          "money_cents", "work_blocked_by", "study_blocked_by", "leisure_blocked_by",
                          "net_worth_cents", "skill_intelligence", "skill_physical", "skill_charisma", "employed", "companies_owned", "company_stars", "company_staff",
                          "companies_in_default", "companies_insolvent", "companies_to_sell", "companies_to_supply", "companies_to_hire", "companies_to_choose", "orders_to_drop", "works_to_take", "hospital_short", "laws_to_vote", "food_days", "companies_to_trim", "offers_to_drop", "properties", "contracts_active", "contracts_waiting", "food_units", "enrolled", "office", "candidate", "army_rank", "in_militia"})


@prepared
def _owned(player_id):
    return (Position.objects.filter(holder_id=player_id, kind=PositionKind.OWNER.value, company__status=CompanyStatus.OPERATING.value).order_by("company_id").values_list("company_id"))


@prepared
def _stars(player_id):
    return (Position.objects.filter(holder_id=player_id, kind=PositionKind.OWNER.value, company__status=CompanyStatus.OPERATING.value).order_by().values_list("company__stars"))


@prepared
def _edible(player_id):
    return InventoryItem.objects.filter(player_id=player_id, product__is_consumable=True).order_by().values_list("quantity")


@prepared
def _titles(player_id):
    return LotTitle.objects.filter(owner_kind="player", owner_id=player_id).order_by().values_list("pk")


@prepared
def _company_titles(company_id):
    return LotTitle.objects.filter(owner_kind="company", owner_id=company_id).order_by().values_list("pk")


@prepared
def _contracts(kind, party_id):
    return Contract.objects.filter(Q(party_a_kind=kind, party_a_id=party_id) | Q(party_b_kind=kind, party_b_id=party_id), status="active").order_by().values_list("pk")


@prepared
def _asked(kind, party_id):
    """Propostas em que falta só a resposta desta parte (a mesma conta do aviso na página inicial do jogador)."""
    return (Contract.objects.filter(Q(party_a_kind=kind, party_a_id=party_id, accepted_a_at__isnull=True) | Q(party_b_kind=kind, party_b_id=party_id, accepted_b_at__isnull=True), status="proposed")
            .order_by().values_list("pk"))


@prepared
def _energy(player_id):
    return Player.objects.filter(pk=player_id).values_list("energy")


def _hospital_short(mandate) -> bool:
    """Só o Prefeito olha: falta comida para a reserva que ele mesmo definiu, contando quem ficou sem ser servido (a página do Governo mostra)."""
    return mandate is not None and mandate.office == "mayor" and hospital.indicators(mandate.territory)["missing_units"] > 0


def observe(player_id: int) -> Dict[str, Any]:
    """Estado PRÓPRIO do jogador. Valores decimais viram texto exato (determinístico, serializável)."""
    return perceive(player_id, with_mask=False)[0]


def perceive(player_id: int, *, with_mask: bool = True):
    """(observação, máscara de ações) do MESMO instante, numa única sessão sincronizada: um catch-up, uma trava e cada dado lido uma vez."""
    with player_services.locked_player(player_id) as (player, at, bal):
        with nested_scope():
            return _state(player_id, player_services.snapshot_of(player, at, bal)), masking.mask_of(player, at, bal) if with_mask else None


def _state(player_id: int, snap) -> Dict[str, Any]:
    account = ledger.player_account(player_id)
    levels = {s.value: v for s, v in get_levels(player_id).items()}
    owned = [pk for pk, in _owned(player_id)]
    states = [finance.state_of(pk) for pk in owned]
    needs = business.needs(owned)
    mandate, soldier = politics.mandate_of(player_id), soldier_of(player_id)
    worth = net_worth_of(player_id)
    return {
        "at": snap.at, "energy": str(snap.energy), "health": str(snap.health), "nutrition": str(snap.nutrition), "burnout": str(snap.burnout),
        "burnout_active": snap.burnout_active, "health_critical": snap.health_critical, "hospitalized": snap.hospitalized,
        "qol_current": str(snap.qol_current.value), "money_cents": ledger.available_of(account.pk),
        "work_blocked_by": list(snap.work_blocked_by), "study_blocked_by": list(snap.study_blocked_by), "leisure_blocked_by": list(snap.leisure_blocked_by),
        "net_worth_cents": 0 if worth is None else int(worth["value"]),
        **{f"skill_{k}": str(v) for k, v in sorted(levels.items())},
        "employed": current_job(player_id) is not None,
        "companies_owned": len(owned), "company_stars": max((stars for stars, in _stars(player_id)), default=0) if owned else 0,
        "company_staff": 0 if not owned else Position.objects.filter(company_id__in=owned, status=PositionStatus.FILLED.value).exclude(kind=PositionKind.OWNER.value).count(),
        "companies_in_default": sum(s is finance.FinancialState.DEFAULT for s in states),
        "companies_insolvent": sum(s in finance.SUSPENDED_STATES for s in states),
        "companies_to_sell": len(needs.sell), "companies_to_supply": len(needs.supply), "companies_to_hire": len(needs.hire), "companies_to_choose": len(needs.choose), "orders_to_drop": len(business.tied_up(player_id, owned, needs.supply)), "works_to_take": len(needs.build), "companies_to_trim": len(needs.trim), "offers_to_drop": len(business.blocking_offers(owned)) if owned else 0, "hospital_short": _hospital_short(mandate),
        "properties": len(_titles(player_id)) + sum(len(_company_titles(pk)) for pk in owned), "contracts_active": len(set(chain(_contracts("player", player_id), *(_contracts("company", pk) for pk in owned)))),
        "contracts_waiting": len(set(chain(_asked("player", player_id), *(_asked("company", pk) for pk in owned)))),
        "food_units": sum(q for q, in _edible(player_id)) + basket.remaining(player_id),
        "enrolled": current_enrollment(player_id) is not None, "office": "" if mandate is None else mandate.office,
        "food_days": purpose.food_days(ledger.available_of(account.pk)), "laws_to_vote": len(purpose.laws_to_vote(player_id)) if mandate is not None and mandate.office == "deputy" else 0,
        "candidate": politics.open_candidacy(player_id) is not None,
        "army_rank": 0 if soldier is None else 1 + list(Rank).index(Rank(soldier.rank)), "in_militia": membership_of(player_id) is not None,
    }


def balance_after(player_id: int) -> Dict[str, Any]:
    """Energia e dinheiro logo depois da ação (21 §21.55): só o que o log de ações registra, sem refazer a observação inteira."""
    energy = _energy(player_id)[0][0]
    return {"energy": str(energy), "money_cents": ledger.available_of_owner(AccountKind.PLAYER, player_id)}


def now() -> int:
    return game_clock.now()
