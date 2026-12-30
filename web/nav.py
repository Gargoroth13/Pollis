"""Navegação do jogador (SITEMAP §2): as 16 áreas e as ações de cada uma. Toda ação registrada aparece em pelo menos uma área (um teste confere)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple


@dataclass(frozen=True)
class Section:
    slug: str
    title: str
    actions: Tuple[str, ...] = ()


SECTIONS: List[Section] = [
    Section("inicio", "Início"),
    Section("personagem", "Meu personagem"),
    Section("dia-a-dia", "Dia a dia", ("work", "study", "leisure", "consume", "auto_consumption", "travel")),
    Section("inventario", "Inventário", ("consume", "auto_consumption", "send_item")),
    Section("trabalho", "Trabalho", ("work", "apply_position", "withdraw_application", "resign")),
    Section("educacao", "Educação", ("study", "enroll_course", "leave_course", "change_school", "apply_teacher", "resign_school", "open_teacher_position", "hire_teacher", "dismiss_school_staff",
                                      "set_school_budget", "appoint_director", "set_school_salary", "supply_school", "buy_school_materials", "set_course_price", "set_school_tuition", "supply_private_school",
                                      "open_school_expansion", "cancel_school_expansion", "take_school_expansion")),
    Section("empresas", "Empresas", ("found_company", "fund_company", "distribute_profit", "upgrade_company", "renounce_owner_pay", "reactivate_owner_pay", "set_production", "start_construction", "set_company_location", "open_position", "close_position",
                                     "approve_application", "reject_application", "dismiss_employee", "grant_administrator", "revoke_administrator", "offer_architect_project", "accept_architect_project", "end_architect_project", "bid_liquidation")),
    Section("mercado", "Mercado", ("buy_offer", "create_offer", "cancel_offer", "create_order", "fill_order", "cancel_order")),
    Section("imoveis", "Imóveis", ("bid_auction", "buy_property", "list_property", "unlist_property", "set_residence", "rent_unit", "renew_rent", "list_rent", "unlist_rent", "change_lot_use")),
    Section("geografia", "Geografia", ("travel",)),
    Section("politica", "Política", ("register_candidacy", "vote", "name_substitute", "choose_provisional_president", "resign_office", "propose_law", "edit_proposal", "withdraw_proposal", "cast_vote", "sanction_proposal",
                                     "veto_proposal", "suggest_law", "adopt_suggestion", "dismiss_suggestion")),
    Section("governo", "Governo", ("budget_transfer", "set_budget_plan", "confirm_budget_plan", "create_public_work", "take_public_work", "cancel_public_work", "open_public_auction", "set_hospital_policy", "buy_hospital_food", "issue_bond", "withdraw_bond", "buy_bond")),
    Section("militar", "Militar", ("enlist", "leave_army", "appoint_officer", "set_army_vacancies", "request_militia", "found_militia", "decide_militia_request", "lead_militia",
                                   "set_militia_anonymity", "donate_militia", "leave_militia", "train", "militia_produce", "upgrade_militia", "open_requisition", "cancel_requisition", "fill_requisition",
                                   "declare_operation", "join_operation", "leave_operation", "withdraw_operation", "mobilize_soldiers", "request_reinforcements")),
    Section("contratos", "Contratos", ("propose_contract:supply", "propose_contract:loan", "propose_contract:government", "accept_contract", "decline_contract", "withdraw_contract", "break_contract")),
    Section("mensagens", "Mensagens", ("send_message", "talk_requisition", "block_player", "unblock_player", "report_message")),
    Section("noticias", "Notícias"),
    Section("ajuda", "Ajuda"),
]
BY_SLUG: Dict[str, Section] = {s.slug: s for s in SECTIONS}
FORM_TITLES = {"propose_contract:supply": "Propor fornecimento", "propose_contract:loan": "Propor empréstimo", "propose_contract:government": "Propor contrato público"}


def action_of(form_id: str) -> str:
    return form_id.split(":")[0]
