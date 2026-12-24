"""Põe uma lei em vigor direto no banco, para testar quem a APLICA sem percorrer o processo legislativo (testado à parte)."""
from core import clock
from legislation.constants import Kind, LawStatus, Status
from legislation.models import Law, Proposal


def enact(key, params, author_id):
    now = clock.now()
    proposal = Proposal.objects.create(law_key=key, kind=Kind.CHANGE.value, params=params, author_id=author_id, created_at=now, discussion_ends_at=now,
                                       scope=f"law:{key}", status=Status.ENACTED.value, closed_at=now)
    return Law.objects.update_or_create(key=key, defaults={"status": LawStatus.IN_FORCE.value, "params": params, "in_force_since": now, "proposal": proposal})[0]
