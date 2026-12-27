"""
Compromissos financeiros assumidos e ainda não vencidos (design/02, complemento D, item 5; design/18): soma BRUTA do que uma parte ainda tem a
pagar nas ocorrências futuras dos seus contratos em vigor. Só LÊ. O que já venceu e não foi pago é `Obligation` (24 §24.9) e não entra aqui.
"""
from typing import Optional

from .constants import RUNNING_STATUSES, PartyKind, Side
from .handlers import get_handler
from .models import Contract


def committed_outflow(kind: PartyKind, entity_id: int, occurrences: Optional[int] = None) -> int:
    """`occurrences`: só as próximas N ocorrências de cada contrato; sem ela, tudo o que falta."""
    total = 0
    running = Contract.objects.filter(status__in=[s.value for s in RUNNING_STATUSES])
    for side, prefix in ((Side.A, "party_a"), (Side.B, "party_b")):
        for c in running.filter(**{f"{prefix}_kind": kind.value, f"{prefix}_id": entity_id}):
            handler = get_handler(c.type)
            if handler is not None:
                total += sum(handler.outflow(c, sequence, side) for sequence in range(c.next_sequence, c.occurrences if occurrences is None else min(c.occurrences, c.next_sequence + occurrences)))
    return total


def register() -> None:
    from companies.profit import register_commitment_provider
    register_commitment_provider("contracts", lambda company_id: committed_outflow(PartyKind.COMPANY, company_id))
