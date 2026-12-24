"""
Cenário inicial do Bot Test (21, "Cenário inicial e governos de partida"; risco R-BT-01; 24 §24.11).

O cenário é uma CONFIGURAÇÃO: todo valor econômico (dotações, leilões) vem dela, e o que faltar é recusado com a lista do que falta, nunca preenchido. O que este módulo
garante é a forma: governos ocupados por contas reais de Bots, com residência na própria cidade, sem território politicamente inoperante e sem NPC.

    {"name": "...", "grants": {"player": c, "union": c, "state": c, "municipality": c},        # centavos; 0 explícito vale
     "governments": true, "service_credit": {"governor": n, "mayor": n} | {},                     # crédito excepcional de serviço (registrado e auditável)
     "auctions": [{"category": "...", "per_city": n, "min_bid_cents": c}],                         # quem abre leilões no jogo ainda é decisão aberta (D-10)
     "world": {"seed": n, "states": n, "cities_per_state": n}}                                    # só se o mundo ainda não existe
"""
from __future__ import annotations

from typing import Any, Dict, List

from django.db import transaction

from budget.constants import Level
from budget.fiscal import account_of
from geography.balance import get_scenario
from geography.constants import CATEGORY_NAMES
from geography.generator import generate_world
from geography.models import City, Lot, State
from ledger import services as ledger
from politics import rules, services as politics
from politics.constants import Office
from politics.models import Mandate
from properties import services as properties
from properties.scenario import grant_residence

from . import population
from .models import BotRun

GRANT_ROLES = ("player", "union", "state", "municipality")
REQUIRED = ("name", "grants", "governments", "service_credit", "auctions")
OPTIONAL = ("world", "note")
AUCTION_KEYS = frozenset({"category", "per_city", "min_bid_cents"})


class ScenarioError(ValueError):
    """Configuração incompleta ou inválida. `problems` lista tudo de uma vez."""

    def __init__(self, problems: List[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def _whole(value: Any, minimum: int = 0) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


def validate(config: Any) -> Dict[str, Any]:
    if not isinstance(config, dict):
        raise ScenarioError(["a configuração deve ser um objeto"])
    problems = [f"falta `{k}`" for k in REQUIRED if k not in config] + [f"chave desconhecida `{k}`" for k in sorted(set(config) - set(REQUIRED) - set(OPTIONAL))]
    if not isinstance(config.get("name", "x"), str) or not config.get("name", "x").strip():
        problems.append("`name` vazio")
    grants = config.get("grants", {})
    if not isinstance(grants, dict):
        problems.append("`grants` deve ser um objeto")
        grants = {}
    for role in GRANT_ROLES:
        if "grants" in config and not _whole(grants.get(role)):
            problems.append(f"dotação de `{role}` não especificada (inteiro em centavos; 0 explícito vale)")
    problems += [f"papel de dotação desconhecido `{r}`" for r in sorted(set(grants) - set(GRANT_ROLES))]
    if "governments" in config and config["governments"] is not True:
        problems.append("`governments` deve ser true: o cenário não pode deixar territórios politicamente inoperantes (R-BT-01)")
    credit = config.get("service_credit", {})
    if not isinstance(credit, dict) or set(credit) - {o.value for o in Office} or not all(_whole(v, 1) for v in credit.values()):
        problems.append("`service_credit` deve ser {cargo: mandatos}")
    for i, a in enumerate(config.get("auctions", []) if isinstance(config.get("auctions", []), list) else [None]):
        if not isinstance(a, dict) or set(a) != AUCTION_KEYS or a["category"] not in CATEGORY_NAMES or not _whole(a["per_city"], 1) or not _whole(a["min_bid_cents"], 1):
            problems.append(f"leilão {i} inválido (precisa de {sorted(AUCTION_KEYS)})")
    if problems:
        raise ScenarioError(problems)
    return config


def _must(result, what: str):
    if not result.ok:
        raise ScenarioError([f"{what}: {result.code} {result.detail}"])
    return result


def seats() -> List[tuple]:
    """(cargo, território, cadeira, cidade de residência): todos os cargos do país."""
    states = list(State.objects.order_by("pk"))
    out = [(Office.PRESIDENT, 0, 0, states[0].capital_id)]
    out += [(Office.GOVERNOR, s.pk, 0, s.capital_id) for s in states]
    out += [(Office.MAYOR, c.pk, 0, c.pk) for c in City.objects.order_by("pk")]
    cities = list(City.objects.order_by("pk").values_list("pk", flat=True))
    out += [(Office.DEPUTY, 0, i, cities[i % len(cities)]) for i in range(rules.deputies_seats())]
    return out


def apply(run: BotRun, config: Any) -> Dict[str, Any]:
    """Monta o mundo de partida de uma execução ainda sem Bots, de uma vez (ou tudo, ou nada)."""
    config = validate(config)
    name = config["name"].strip()
    with transaction.atomic():
        run = BotRun.objects.select_for_update().get(pk=run.pk)
        if run.bots_created:
            raise ScenarioError(["a execução já tem Bots: o cenário é o ponto de partida"])
        if not State.objects.exists():
            generate_world(get_scenario(**config.get("world", {})))
        ledger.create_scenario(name, {r: config["grants"][r] for r in GRANT_ROLES})
        _must(ledger.activate_scenario(name, GRANT_ROLES), "ativar cenário")
        treasuries = [(Level.UNION, 0, "union")] + [(Level.STATE, s, "state") for s in State.objects.order_by("pk").values_list("pk", flat=True)]
        treasuries += [(Level.MUNICIPALITY, c, "municipality") for c in City.objects.order_by("pk").values_list("pk", flat=True)]
        for level, territory, role in treasuries:
            _must(ledger.grant_for_role(account_of(level, territory).pk, role), f"dotação {role} {territory}")
        places = seats()
        if len(places) > run.target_population:
            raise ScenarioError([f"a população-alvo ({run.target_population}) não cobre os {len(places)} cargos do país"])
        for office, territory, seat, city in places:
            bot = population.create_bot(run, {"archetype": "politician"})
            _must(grant_residence(bot.player_id, city, scenario=name), "residência")
            for previous, terms in sorted(config["service_credit"].items()):
                if (office, previous) in ((Office.PRESIDENT, "governor"), (Office.GOVERNOR, "mayor")):
                    _must(politics.grant_service_credit(bot.player_id, Office(previous), terms, scenario=name), "crédito de serviço")
            _must(politics.seed_mandate(bot.player_id, office, territory, scenario=name, seat=seat), f"posse {office.value}")
        auctions = _open_auctions(config["auctions"])
        run.refresh_from_db()
        run.config = {**run.config, "scenario": config}
        run.save(update_fields=["config"])
        empty = inoperative()
        if empty:
            raise ScenarioError([f"cargos vagos depois do cenário: {empty}"])
        return {"scenario": name, "officeholders": len(places), "auctions": auctions, "treasuries": len(treasuries)}


def _open_auctions(specs) -> int:
    n = 0
    for spec in specs:
        for city in City.objects.order_by("pk"):
            lots = Lot.objects.filter(neighborhood__city=city, category=spec["category"], occupation="empty").order_by("pk").values_list("pk", flat=True)
            opened = 0
            for lot in lots.iterator():
                if opened == spec["per_city"]:
                    break
                opened += properties.open_auction(lot, spec["min_bid_cents"]).ok
            n += opened
    return n


def inoperative() -> List[Dict[str, Any]]:
    """Cargos sem titular agora (R-BT-01). Serve ao cenário e ao Dashboard."""
    held = set(Mandate.objects.filter(ended_at__isnull=True).values_list("office", "territory", "seat"))
    return [{"office": o.value, "territory": t, "seat": s} for o, t, s, _ in seats() if (o.value, t, s) not in held]
