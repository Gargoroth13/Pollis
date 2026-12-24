"""
Partes relacionadas: quem decide pelos dois lados de um negócio. Definição única, usada por avaliações, auditoria e transparência.

Controlador = o próprio jogador, ou o Dono da empresa (o da falência, se ela já foi liquidada). Duas partes são relacionadas quando têm o mesmo controlador. Governo não tem controlador
privado: nunca é parte relacionada por esta regra (conflito de interesse de governante é outra pergunta).
"""
from __future__ import annotations

from typing import Dict, Iterable, Optional, Tuple

from .constants import PositionKind
from .models import Position

Party = Tuple[str, Optional[int]]


def controllers(parties: Iterable[Party]) -> Dict[Party, Optional[int]]:
    """{parte: jogador que a controla} com uma consulta só."""
    parties = {(str(getattr(k, "value", k)), i) for k, i in parties}
    owners = dict(Position.objects.filter(company_id__in=[i for k, i in parties if k == "company"], kind=PositionKind.OWNER.value).values_list("company_id", "holder_id"))
    return {(k, i): i if k == "player" else owners.get(i) if k == "company" else None for k, i in parties}


def related(a: Party, b: Party) -> bool:
    who = controllers([a, b])
    x, y = (who[(str(getattr(k, "value", k)), i)] for k, i in (a, b))
    return x is not None and x == y
