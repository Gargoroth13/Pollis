"""
Regras da Política que só LEEM (design/06): território e residência, lei em vigor, elegibilidade e cadeiras. A disponibilidade no Action Registry, a execução e a
sucessão usam as mesmas funções.
"""
from __future__ import annotations

from datetime import datetime
from core.readscope import steady
from decimal import Decimal
from typing import Any, Callable, Dict, FrozenSet, List, Optional

from django.db.models import Sum

from companies import legal
from contracts.constants import Frequency
from contracts.schedule import shift
from core.timeline import game_tz, local_dt
from geography.models import City, State
from geography.services import national_capital
from legislation.laws import in_force_value
from players.models import Player
from players.services import ActionResult
from properties.models import ActiveResidence
from skills.constants import Skill
from skills.services import get_levels
from travel.services import default_initial_lot
from core.prepared import first, prepared

from . import params
from .constants import Office
from .models import Candidacy, Mandate, ServiceCredit

OPEN = ("registration", "voting")
DiplomaProvider = Callable[[int], FrozenSet[str]]
_diplomas: Dict[str, DiplomaProvider] = {}


def register_diploma_provider(name: str, fn: DiplomaProvider) -> None:
    """Universidades (P1.06c) informam os diplomas do jogador. Sem provedor ninguém tem diploma: a exigência é fixa (11 §11.4.1) e não é relaxada."""
    if name in _diplomas:
        raise ValueError(f"provedor de diploma duplicado: {name}")
    _diplomas[name] = fn


def unregister_diploma_provider(name: str) -> None:      # para testes
    _diplomas.pop(name, None)


def diplomas_of(player_id: int) -> FrozenSet[str]:
    return frozenset().union(*(fn(player_id) for fn in _diplomas.values())) if _diplomas else frozenset()


def refuse(code: str, **detail) -> ActionResult:
    return ActionResult(False, code, detail)


# --- território e residência ---------------------------------------------------------------------------------------------------

def territory_exists(office: Office, territory: Any) -> bool:
    if not isinstance(territory, int) or isinstance(territory, bool):
        return False
    if office is Office.GOVERNOR:
        return State.objects.filter(pk=territory).exists()
    if office is Office.MAYOR:
        return City.objects.filter(pk=territory).exists()
    return territory == 0


def residence_city(player_id: int) -> Optional[int]:
    """Cidade onde o jogador RESIDE: a do imóvel da residência ativa; sem ela, a da moradia inicial garantida (a capital; 11 §11.5.2)."""
    from properties.housing import residence_row
    row = residence_row(player_id)
    return row.unit.building.lot.neighborhood.city_id if row is not None else initial_city()


@steady
def initial_city() -> Optional[int]:
    """A cidade de `travel.default_initial_lot`: a capital do país. Só um mundo sem capital precisa procurar o lote."""
    capital = national_capital()
    if capital is not None:
        return capital
    lot = default_initial_lot()
    return None if lot is None else lot.neighborhood.city_id


def resides_in(player_id: int, office: Office, territory: int) -> bool:
    if office in (Office.PRESIDENT, Office.DEPUTY):
        return True                                       # há um só país: todo jogador reside nele
    city = residence_city(player_id)
    if city is None:
        return False
    return city == territory if office is Office.MAYOR else City.objects.filter(pk=city, state_id=territory).exists()


def deputies_seats() -> int:
    """06.18, com a população do momento em que a janela abre."""
    return max(params.MIN_DEPUTIES, Player.objects.count() // params.PLAYERS_PER_DEPUTY)


# --- leis ------------------------------------------------------------------------------------------------------------------------

def rules_in_force(office: Office) -> Dict[str, Any]:
    """O que a lei manda AGORA. A eleição guarda esta fotografia ao abrir a janela (06.9: mudanças só valem para janelas abertas depois delas)."""
    return {
        "account_days": in_force_value("candidate_account_days", "days", params.CANDIDATE_ACCOUNT_DAYS),
        "charisma": in_force_value("candidate_charisma", "level", params.CANDIDATE_CHARISMA),
        "governor_experience": in_force_value("governor_experience", "terms", params.EXPERIENCE_TERMS),
        "president_experience": in_force_value("president_experience", "terms", params.EXPERIENCE_TERMS),
        "max_consecutive": in_force_value("max_consecutive_terms", "terms", params.MAX_CONSECUTIVE_TERMS),
        "term_months": in_force_value(f"term_months_{office.value}", "months", params.TERM_MONTHS[office.value]),
    }


def salary_of(office: Office) -> int:
    """06.11: salário mínimo nacional × multiplicador do cargo, por dia, em centavos."""
    multiplier = Decimal(in_force_value(f"salary_multiplier_{office.value}", "multiplier", params.SALARY_MULTIPLIER[office.value]))
    return int(legal.minimum_wage() * multiplier)


def add_months(at: int, months: int) -> int:
    """Mesmo horário local, `months` meses de calendário depois (limitado ao fim do mês), como as ocorrências mensais dos contratos."""
    start = local_dt(at)
    day = datetime.fromordinal(shift(start.date().toordinal(), Frequency.MONTHLY, months))
    return int(datetime(day.year, day.month, day.day, start.hour, start.minute, start.second, tzinfo=game_tz()).timestamp())


# --- elegibilidade (06.3, 06.4, 06.9) ----------------------------------------------------------------------------------------------

def completed_terms(player_id: int, office: Office) -> int:
    """Mandatos CONCLUÍDOS (experiência): estatutários completos, mais o crédito explícito de cenário."""
    credit = ServiceCredit.objects.filter(player_id=player_id, office=office.value).aggregate(s=Sum("terms"))["s"] or 0
    return Mandate.objects.filter(holder_id=player_id, office=office.value, credited=True).count() + credit


def consecutive_if_starting(player_id: int, office: Office, territory: int) -> int:
    """
    Nº que um mandato iniciado agora teria na série CONSECUTIVA (06.9). A série continua se o último mandato do cargo (na cadeira ou território) foi dele. Na Câmara,
    qualquer cadeira conta: o cargo é o mesmo; a série quebra se ele ficou fora de uma legislatura inteira.
    """
    mine = Mandate.objects.filter(holder_id=player_id, office=office.value, territory=territory).order_by("-started_at", "-id").first()
    if mine is None:
        return 1
    if mine.ended_at is not None:
        after = Mandate.objects.filter(office=office.value, territory=territory, started_at__gte=mine.ended_at).exclude(pk=mine.pk).exclude(holder_id=player_id)
        if office is Office.DEPUTY:
            after = after.exclude(election_id__isnull=True).filter(election__kind="regular", election__opened_at__gte=mine.ended_at)
        if after.exists():
            return 1
    return mine.consecutive + 1


def eligibility(player_id: int, office: Office, territory: int, rules: Dict[str, Any], now: int) -> List[Dict[str, Any]]:
    """Todos os requisitos, cumpridos ou não, com o que se tem e o que se pede (20)."""
    player = Player.objects.get(pk=player_id)
    charisma = get_levels(player_id)[Skill.CHARISMA]
    days = max(0, now - player.created_at_game) // params.DAY
    checks = [
        {"key": "account_days", "ok": days >= rules["account_days"], "have": days, "need": rules["account_days"]},
        {"key": "charisma", "ok": charisma >= rules["charisma"], "have": str(charisma), "need": rules["charisma"]},
        {"key": "residence", "ok": resides_in(player_id, office, territory), "territory": territory},
    ]
    serial = consecutive_if_starting(player_id, office, territory)
    checks.append({"key": "consecutive_terms", "ok": serial <= rules["max_consecutive"], "have": serial, "need": rules["max_consecutive"]})
    if office in (Office.GOVERNOR, Office.PRESIDENT):
        before = Office.MAYOR if office is Office.GOVERNOR else Office.GOVERNOR
        need, have = rules[f"{office.value}_experience"], completed_terms(player_id, before)
        checks.append({"key": f"experience_{before.value}", "ok": have >= need, "have": have, "need": need})
    if office is Office.PRESIDENT:
        held = diplomas_of(player_id) & params.DIPLOMAS_FOR_PRESIDENT
        checks.append({"key": "diploma", "ok": bool(held), "have": sorted(held), "need": sorted(params.DIPLOMAS_FOR_PRESIDENT)})
    return checks


def missing(checks: List[Dict[str, Any]]) -> List[str]:
    return [c["key"] for c in checks if not c["ok"]]


def open_candidacy(player_id: int) -> Optional[Candidacy]:
    return first(_open_candidacy(player_id))


@prepared
def _open_candidacy(player_id):
    return Candidacy.objects.filter(player_id=player_id, election__status__in=OPEN).select_related("election").order_by("pk")[:1]


@prepared
def _mandate(player_id):
    return Mandate.objects.filter(holder_id=player_id, ended_at__isnull=True).order_by("pk")[:1]


@steady
def mandate_of(player_id: int) -> Optional[Mandate]:
    return first(_mandate(player_id))


def holder(office: Office, territory: int = 0) -> Optional[int]:
    return Mandate.objects.filter(office=office.value, territory=territory, ended_at__isnull=True).values_list("holder_id", flat=True).first()


def deputies() -> List[int]:
    return sorted(Mandate.objects.filter(office=Office.DEPUTY.value, ended_at__isnull=True).values_list("holder_id", flat=True))
