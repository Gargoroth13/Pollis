"""Sistema do jogo a que cada ação pertence (21 §21.36, §21.40): só para medir cobertura, conhecimento e reward. Não altera nem filtra ação nenhuma."""
from __future__ import annotations

from typing import Dict

SYSTEM_OF: Dict[str, str] = {
    "work": "career", "study": "education", "leisure": "daily", "consume": "inventory", "auto_consumption": "inventory", "send_item": "inventory",
    "travel": "travel", "change_school": "education", "supply_school": "education", "enroll_course": "education", "leave_course": "education", "set_school_budget": "education", "set_school_salary": "education", "buy_school_materials": "education", "set_course_price": "education", "set_school_tuition": "education",
    "supply_private_school": "education", "open_school_expansion": "education", "cancel_school_expansion": "education", "take_school_expansion": "companies", "grant_administrator": "companies", "revoke_administrator": "companies",
    "offer_architect_project": "companies", "accept_architect_project": "career", "end_architect_project": "companies", "appoint_director": "education", "open_teacher_position": "education", "apply_teacher": "education", "hire_teacher": "education", "dismiss_school_staff": "education", "resign_school": "education",
    "apply_position": "career", "withdraw_application": "career", "resign": "career",
    "found_company": "companies", "fund_company": "companies", "distribute_profit": "companies", "upgrade_company": "companies", "renounce_owner_pay": "companies", "reactivate_owner_pay": "companies", "open_position": "companies", "close_position": "companies",
    "approve_application": "companies", "reject_application": "companies", "dismiss_employee": "companies", "set_production": "companies",
    "start_construction": "companies", "set_company_location": "companies", "bid_liquidation": "companies",
    "create_offer": "market", "cancel_offer": "market", "buy_offer": "market", "create_order": "market", "cancel_order": "market", "fill_order": "market",
    "propose_contract": "contracts", "accept_contract": "contracts", "decline_contract": "contracts", "withdraw_contract": "contracts", "break_contract": "contracts",
    "bid_auction": "properties", "list_property": "properties", "unlist_property": "properties", "buy_property": "properties", "set_residence": "properties",
    "send_message": "social", "talk_requisition": "social", "block_player": "social", "unblock_player": "social", "report_message": "social",
    "list_rent": "properties", "unlist_rent": "properties", "rent_unit": "properties", "renew_rent": "properties", "change_lot_use": "properties",
    "register_candidacy": "politics", "vote": "politics", "name_substitute": "politics", "resign_office": "politics",
    "propose_law": "legislation", "edit_proposal": "legislation", "withdraw_proposal": "legislation", "cast_vote": "legislation", "sanction_proposal": "legislation",
    "veto_proposal": "legislation", "suggest_law": "legislation", "adopt_suggestion": "legislation", "dismiss_suggestion": "legislation",
    "set_army_vacancies": "military", "enlist": "military", "leave_army": "military", "appoint_officer": "military",
    "found_militia": "organizations", "request_militia": "organizations", "decide_militia_request": "organizations", "leave_militia": "organizations",
    "lead_militia": "organizations", "set_militia_anonymity": "organizations", "donate_militia": "organizations", "upgrade_militia": "organizations", "militia_produce": "organizations", "open_requisition": "organizations",
    "cancel_requisition": "organizations", "fill_requisition": "market", "train": "military", "mobilize_soldiers": "military", "request_reinforcements": "military",
    "declare_operation": "military", "join_operation": "military", "leave_operation": "military", "withdraw_operation": "military",
    "issue_bond": "budget", "withdraw_bond": "budget", "buy_bond": "budget",
    "budget_transfer": "budget", "set_hospital_policy": "hospital", "choose_provisional_president": "politics", "buy_hospital_food": "hospital", "create_public_work": "budget", "cancel_public_work": "budget", "take_public_work": "budget", "open_public_auction": "properties", "set_budget_plan": "budget", "confirm_budget_plan": "budget",
}
SOCIAL_ACTIONS = frozenset({"propose_contract", "accept_contract", "apply_position", "approve_application", "open_position", "send_item", "vote",
                            "register_candidacy", "rent_unit", "buy_property", "cast_vote", "buy_offer",
                            "request_militia", "decide_militia_request", "donate_militia", "join_operation"})


def system_of(action_id: str) -> str:
    """Ação nova sem mapeamento aparece como `other` (e um teste acusa), nunca some da cobertura."""
    return SYSTEM_OF.get(action_id, "other")
