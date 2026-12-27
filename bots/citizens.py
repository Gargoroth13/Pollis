"""
Cidadãos que já viviam no país antes do dia zero (P-16; mandato do GD de 2026-12-27, 5.1): contas com idades diferentes e a história que uma vida dessas deixaria.

Só pelo cenário (`citizens`) e sempre com registro: cada um tem um `CitizenHistory` com a idade, os pontos de skill, o diploma e os mandatos anteriores que recebeu. Os requisitos
eleitorais continuam os mesmos; o que muda é que existe gente que os cumpre. Nada disto vira dinheiro, imóvel, empresa ou especialização. Quem entra depois da partida é jogador novo.

    {"established_percent": 0..100, "max_account_days": n}

Tudo é sorteado pela seed do Bot: a mesma execução dá os mesmos cidadãos.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List

from companies.params import ProvisionalRow
from django.db.models import F
from skills.constants import Skill
from players.models import Player
from military import params as military_params
from military.models import Soldier
from politics import params as politics_params, rules, services as politics
from politics.constants import Office
from schools import learning, university
from skills.models import PlayerSkill
from skills.services import ensure_skill_rows

from .constants import Archetype
from .models import Bot, CitizenHistory
from .seeds import derive_seed, rng_for

KEYS = frozenset({"established_percent", "max_account_days"})

# Números provisórios (PV-32) [PROV]. As regras deixam ganhar dezenas de pontos por dia a quem só estuda: aqui fica bem abaixo, para que o veterano comece à frente sem ficar fora de alcance.
SKILL_PER_SCHOOL_DAY = (1, 5)                      # faixa de dedicação durante a fase escolar
SKILL_PER_ADULT_DAY = (0, 2)                       # depois dela
GRADUATE_PERCENT = 30                              # dos que tiveram tempo de se formar depois da escola
SERVED_PERCENT = 10                                # dos políticos com idade para isso, quantos já foram Prefeitos


def provisional_table() -> List[ProvisionalRow]:
    return [ProvisionalRow("bots", "citizens.skill_per_school_day", str(SKILL_PER_SCHOOL_DAY), "pontos por dia de fase escolar", "P-16 [PROV]"),
            ProvisionalRow("bots", "citizens.skill_per_adult_day", str(SKILL_PER_ADULT_DAY), "pontos por dia depois dela", "P-16 [PROV]"),
            ProvisionalRow("bots", "citizens.graduate_percent", str(GRADUATE_PERCENT), "% dos adultos com diploma", "P-16 [PROV]"),
            ProvisionalRow("bots", "citizens.served_percent", str(SERVED_PERCENT), "% dos políticos com mandato anterior", "P-16 [PROV]")]


def problems(config: Any) -> List[str]:
    if not isinstance(config, dict) or set(config) != KEYS:
        return [f"`citizens` precisa de {sorted(KEYS)}"]
    ok = all(isinstance(v, int) and not isinstance(v, bool) for v in config.values()) and 0 <= config["established_percent"] <= 100 and config["max_account_days"] >= politics_params.CANDIDATE_ACCOUNT_DAYS
    return [] if ok else [f"`citizens`: percentual de 0 a 100 e idade máxima de pelo menos {politics_params.CANDIDATE_ACCOUNT_DAYS} dias (a exigida para ser candidato)"]


def establish(bot: Bot, config: Dict[str, int], scenario: str, now: int, *, always: bool = False) -> CitizenHistory | None:
    """Dá ao Bot, uma única vez e no dia zero, a idade e a história sorteadas. `always`: quem ocupa cargo ou já é militar tem idade para isso."""
    rng, law = rng_for(derive_seed(bot.seed, "citizen")), rules.rules_in_force(Office.MAYOR)
    if not always and rng.randrange(100) >= config["established_percent"]:
        return None
    need = law["account_days"] if always else 1
    days = rng.randint(min(need, config["max_account_days"]), config["max_account_days"])
    school_days = min(days, learning.phase_days())
    points = Decimal(school_days) * rng.randint(*SKILL_PER_SCHOOL_DAY) + Decimal(days - school_days) * rng.randint(*SKILL_PER_ADULT_DAY)
    weights = [rng.randint(1, 5) for _ in Skill]
    skills = {s.value: str((points * w / sum(weights)).quantize(Decimal("0.01"))) for s, w in zip(sorted(Skill, key=lambda s: s.value), weights)}
    born = now - days * politics_params.DAY
    course = None
    if days - school_days >= max(c.duration_days for c in university.COURSES.values()) and rng.randrange(100) < GRADUATE_PERCENT:
        course = rng.choice(sorted(university.COURSES))
    served = {}
    if bot.archetype == Archetype.POLITICIAN.value and days >= law["account_days"] + 30 * law["term_months"] and rng.randrange(100) < SERVED_PERCENT:
        served = {Office.MAYOR.value: 1}
    service = Soldier.objects.filter(player_id=bot.player_id, ended_at__isnull=True).first()
    if service is not None:                                                                  # quem já era militar serve desde que pôde: sem isto ninguém seria mobilizável no primeiro mês (19 §19.1.3)
        served = {**served, "army_days": rng.randint(min(days, military_params.MIN_SERVICE_SECONDS // politics_params.DAY), days)}
        Soldier.objects.filter(pk=service.pk).update(enlisted_at=now - served["army_days"] * politics_params.DAY)
    row = CitizenHistory.objects.create(bot=bot, scenario=scenario, account_days=days, skills=skills, course=course, served=served, at=now)
    Player.objects.filter(pk=bot.player_id).update(created_at_game=born)
    ensure_skill_rows(bot.player)
    for skill, gained in skills.items():
        PlayerSkill.objects.filter(player_id=bot.player_id, skill=skill).update(level=F("level") + Decimal(gained))
    if course:
        university.grant_diploma(bot.player_id, course, scenario=scenario, at=now)
    for office, terms in served.items():
        if office == "army_days":
            continue
        res = politics.grant_service_credit(bot.player_id, Office(office), terms, scenario=scenario)
        if not res.ok:
            raise ValueError(f"mandato anterior: {res.code}")
    return row


def populate(run, config: Dict[str, int], scenario: str, now: int, always: set) -> Dict[str, int]:
    """Aplica a todos os Bots do dia zero e encerra a fase escolar de quem já passou dela."""
    made = [h for b in Bot.objects.filter(run=run).select_related("player").order_by("index") if (h := establish(b, config, scenario, now, always=b.player_id in always)) is not None]
    learning.finish_phase(now)
    return {"established": len(made), "graduates": sum(1 for h in made if h.course), "eldest_days": max((h.account_days for h in made), default=0)}
