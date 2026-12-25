"""Textos das recusas mais comuns. Código sem texto aparece como está: a tela nunca esconde o motivo."""
from __future__ import annotations

from typing import Any, Dict

REASONS: Dict[str, str] = {
    "NOT_ENOUGH_ENERGY": "Energia insuficiente.", "INSUFFICIENT_ENERGY": "Energia insuficiente.", "INSUFFICIENT_FUNDS": "Dinheiro insuficiente.", "HOSPITALIZED": "Você está hospitalizado.",
    "BURNOUT_ACTIVE": "Você está em burnout.", "TRAVELING": "Você está viajando.", "IN_TRANSIT": "Você está viajando.", "NOT_OWNER": "Só o Dono da empresa pode fazer isso.",
    "COMPANY_IN_DEFAULT": "A empresa está inadimplente: quite as dívidas vencidas primeiro.", "COMPANY_INSOLVENT": "A empresa está insolvente e suspendeu o trabalho.",
    "COMPANY_NO_PRODUCT": "A empresa ainda não escolheu o que produzir.", "COMPANY_IN_SETUP": "A produção está em preparação.", "NO_ENROLLMENT": "Você não está matriculado.",
    "NOT_ELIGIBLE": "Você ainda não cumpre os requisitos do cargo.", "NOT_AT_GOVERNMENT_SEAT": "Para se candidatar é preciso estar na sede do governo do cargo. Viaje até lá e tente de novo.", "NO_OFFICE": "Você não ocupa cargo político.", "ALREADY_VOTED": "Você já votou nesta eleição.",
    "PARAM_UNSPECIFIED": "Esta ação ainda não tem valor definido no jogo.", "HAS_JOB": "Você tem um emprego.", "OWNS_COMPANY": "Você é dono de uma empresa.",
    "HOLDS_POLITICAL_OFFICE": "Você ocupa um cargo político.", "NOT_PRESIDENT": "Só o Presidente pode fazer isso.", "NOT_LEADER": "Só o líder da milícia pode fazer isso.",
    "NOT_A_MEMBER": "Não é membro da milícia.", "NOT_A_SOLDIER": "Não é militar.", "NOT_EMPLOYED": "Você não tem emprego.", "NO_VACANCY": "Não há vaga neste quartel.", "INVALID_PARAMS": "Confira os campos do formulário.",
    "INSUFFICIENT_STOCK": "Estoque insuficiente.", "QUANTITY_NOT_AVAILABLE": "Não há essa quantidade à venda.", "SALES_CAPACITY_EXCEEDED": "A loja não consegue vender tanto hoje.", "NAME_TAKEN": "Este nome já existe.", "TARGET_REQUIRED": "Escolha uma opção.",
}
STATE = {"at": "Momento", "energy": "Energia", "health": "Saúde", "nutrition": "Nutrição", "burnout": "Burnout", "money_cents": "Dinheiro"}


def reason(code: str, detail: Any = None) -> str:
    text = REASONS.get(code)
    return text if text is not None else f"Não foi possível: {code.replace('_', ' ').lower()}."
