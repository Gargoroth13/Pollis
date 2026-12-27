"""Auditoria dos cidadãos de partida (P-16): o que o cenário deu é o que está no registro, e nada fora dele (só leitura)."""
from __future__ import annotations

from typing import Any, Dict

from military.models import Soldier
from players.models import Player
from politics.models import ServiceCredit
from schools.models import Diploma

from .models import Bot, CitizenHistory

DAY = 86_400


def audit_bots() -> Dict[str, Any]:
    findings = []
    rows = {h.bot.player_id: h for h in CitizenHistory.objects.select_related("bot")}
    born = dict(Player.objects.filter(pk__in=Bot.objects.values("player_id")).values_list("pk", "created_at_game"))
    for player_id, created in Bot.objects.values_list("player_id", "created_game_at"):
        h = rows.get(player_id)
        expected = created if h is None else h.at - h.account_days * DAY
        if born[player_id] != expected:
            findings.append({"code": "ACCOUNT_AGE_WITHOUT_RECORD", "player": player_id, "have": born[player_id], "expected": expected})
    for d in Diploma.objects.filter(player_id__in=born).exclude(scenario=""):
        if d.player_id not in rows or rows[d.player_id].course != d.course:
            findings.append({"code": "SCENARIO_DIPLOMA_WITHOUT_RECORD", "player": d.player_id, "course": d.course})
    for player_id, h in rows.items():
        for office, terms in h.served.items():
            if office == "army_days":
                if not Soldier.objects.filter(player_id=player_id, enlisted_at=h.at - terms * DAY).exists():
                    findings.append({"code": "ARMY_SERVICE_WITHOUT_RECORD", "player": player_id})
            elif not ServiceCredit.objects.filter(player_id=player_id, office=office, terms=terms, scenario=h.scenario).exists():
                findings.append({"code": "SERVICE_WITHOUT_CREDIT", "player": player_id, "office": office})
    return {"ok": not findings, "findings": findings}
