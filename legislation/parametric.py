"""
Catálogo real de leis paramétricas do primeiro Bot Test (design/11). Aqui só se DECLARA cada lei: X, mínimo, máximo, padrão e coerência. Quem aplica o
valor é o sistema dono, que o lê com `laws.in_force_value`; o padrão vem da tabela de parâmetros dele, para haver um número só.

Só entram leis cujo sistema existe (11 §11.8, princípio 3). Ficam de fora, até o sistema existir (`PENDING`): subsídio setorial (P1.09d), IPTU (valor do imóvel não definido), controle de aluguel (não há reajuste de contrato) e campanhas (11 §11.6; P1.09d).

Grupo acoplado `{W, T, multiplicadores}` (11 §11.1.0.1): uma proposta ativa por vez no grupo, porque a validade de uma depende das outras.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List

from ledger.constants import MAX_AMOUNT

from . import catalog
from .catalog import LawContext, LawSpec, ParamSpec

WAGES = "wages"
OFFICES = ("president", "governor", "mayor", "deputy")
MULTIPLIER_LAW = {office: f"salary_multiplier_{office}" for office in OFFICES}
TERM_LAW = {office: f"term_months_{office}" for office in OFFICES}
PENDING = {
    "sector_subsidy": "subsídios (P1.09d)", "property_tax": "valor do imóvel não definido (10a, G11)",
    "rent_control": "não existe reajuste de contrato de aluguel (10 §10)", "campaigns": "projetos temporários (11 §11.6; P1.09d)"}


def _check(key: str, ok: bool, **detail: Any) -> Dict[str, Any]:
    return {"key": key, "ok": ok, "reason": "ok" if ok else key, **detail}


def _wage_coherence(minimum: int, ceiling, multipliers: Dict[str, Any]) -> List[Dict[str, Any]]:
    """11 §11.1.0: `T ≥ W` e `T` ≥ maior salário político vigente (`W × maior multiplicador`)."""
    if ceiling is None:
        return [_check("ceiling_covers_wages", True, ceiling=None)]
    highest = Decimal(minimum) * max(Decimal(m) for m in multipliers.values())
    return [_check("ceiling_not_below_minimum_wage", ceiling >= minimum, ceiling=ceiling, minimum_wage=minimum),
            _check("ceiling_not_below_political_salary", ceiling >= highest, ceiling=ceiling, highest_political_salary=str(highest))]


def _wages_with(ctx: LawContext, **changed) -> List[Dict[str, Any]]:
    minimum = changed.get("minimum", ctx.value_of("minimum_wage", "cents"))
    ceiling = changed["ceiling"] if "ceiling" in changed else ctx.value_of("wage_ceiling", "cents")
    multipliers = {o: ctx.value_of(MULTIPLIER_LAW[o], "multiplier") for o in OFFICES}
    multipliers.update(changed.get("multipliers", {}))
    return _wage_coherence(minimum, ceiling, multipliers)


def specs() -> List[LawSpec]:
    from budget import params as budget
    from budget.constants import Area
    from companies import params as companies
    from contracts import params as contracts
    from market import params as market, subsidy
    from politics import params as politics
    from properties import params as properties
    from schools import params as schools

    def percent(low, high, default):
        return (ParamSpec("percent", "decimal", str(low), str(high), str(default)),)

    laws = [
        LawSpec("sales_tax", "Imposto sobre vendas", percent(0, 50, contracts.SALES_TAX_RATE * 100), source="11 §11.1", newsworthy=True),
        LawSpec("income_tax", "Imposto de renda", percent(0, 50, companies.INCOME_TAX_RATE * 100), source="11 §11.1", newsworthy=True),
        LawSpec("minimum_wage", "Salário mínimo", (ParamSpec("cents", "int", 0, 100_000, companies.MIN_WAGE_PER_DAY_CENTS),), group=WAGES,
                validators=(lambda v, ctx: _wages_with(ctx, minimum=v["cents"]),), source="11 §11.1", newsworthy=True),
        LawSpec("wage_ceiling", "Teto salarial", (ParamSpec("cents", "int", 5_000, MAX_AMOUNT, companies.WAGE_CEILING_PER_DAY_CENTS, nullable=True),), group=WAGES,
                validators=(lambda v, ctx: _wages_with(ctx, ceiling=v["cents"]),), source="11 §11.1", newsworthy=True),
        LawSpec("antitrust", "Regulação antitruste", (ParamSpec("max_companies", "int", 1, 100, companies.MAX_COMPANIES_OF_TYPE),), source="11 §11.1", newsworthy=True),
        LawSpec("deficit_ceiling", "Teto de déficit público", percent(*budget.DEFICIT_CEILING_RANGE, budget.DEFICIT_CEILING_PCT), source="11 §11.2; 24 §24.16"),
        LawSpec("debt_limit", "Limite da dívida pública", percent(*budget.DEBT_LIMIT_RANGE, budget.DEBT_LIMIT_PCT), source="09 §23; GD 2026-12-27 (6.4)"),
        LawSpec("bond_interest", "Juros máximos dos títulos públicos (30 dias)", percent(*budget.BOND_INTEREST_RANGE, budget.BOND_INTEREST_PCT_30D), source="09 §21; GD 2026-12-27 (6.5)"),
        LawSpec("bond_term", "Prazo máximo dos títulos públicos", (ParamSpec("days", "int", *budget.BOND_TERM_RANGE, budget.BOND_MAX_TERM_DAYS),), source="09 §21; GD 2026-12-27 (6.5)"),
        LawSpec("private_tuition_cap", "Teto da mensalidade de escola particular", (ParamSpec("cents", "int", *schools.TUITION_CAP_RANGE, schools.TUITION_CAP_CENTS, nullable=True),), source="03 §6.1; GD 2026-12-27 (4.3)"),
        LawSpec("course_price", "Preço dos cursos universitários", (ParamSpec("floor_cents", "int", *schools.COURSE_PRICE_FLOOR_RANGE, schools.COURSE_PRICE_FLOOR_CENTS),
                                                                    ParamSpec("ceiling_cents", "int", *schools.COURSE_PRICE_CEILING_RANGE, schools.COURSE_PRICE_CEILING_CENTS)), source="GD 2026-12-27 (4.2)"),
        LawSpec("property_cap_player", "Teto de posse de imóveis: jogador", (ParamSpec("max_properties", "int", 1, 50, properties.OWNERSHIP_CAP),), source="11 §11.3"),
        LawSpec("property_tax", "IPTU (por ano, sobre o valor do imóvel)", (ParamSpec("percent", "decimal", *map(str, properties.PROPERTY_TAX_RANGE), str(properties.PROPERTY_TAX_PERCENT)),), source="11 §11.3; R-04, GD 2026-12-30"),
        LawSpec("rent_control", "Controle de aluguel (reajuste máximo na renovação)", (ParamSpec("percent", "decimal", *map(str, properties.RENT_ADJUSTMENT_RANGE), str(properties.RENT_ADJUSTMENT_PERCENT)),), source="11 §11.3; R-05, GD 2026-12-30"),
        LawSpec("property_cap_company", "Teto de posse de imóveis: empresa", (ParamSpec("max_properties", "int", 1, 50, properties.OWNERSHIP_CAP),), source="11 §11.3"),
        LawSpec("candidate_account_days", "Idade mínima da conta para candidatura", (ParamSpec("days", "int", 30, 300, politics.CANDIDATE_ACCOUNT_DAYS),), source="11 §11.4"),
        LawSpec("candidate_charisma", "Carisma mínimo para candidatura", (ParamSpec("level", "int", 0, 100, politics.CANDIDATE_CHARISMA),), source="11 §11.4"),
        LawSpec("governor_experience", "Experiência mínima para Governador", (ParamSpec("terms", "int", 1, 10, politics.EXPERIENCE_TERMS),), source="11 §11.4"),
        LawSpec("president_experience", "Experiência mínima para Presidente", (ParamSpec("terms", "int", 1, 10, politics.EXPERIENCE_TERMS),), source="11 §11.4"),
        LawSpec("max_consecutive_terms", "Limite de mandatos consecutivos", (ParamSpec("terms", "int", 1, 10, politics.MAX_CONSECUTIVE_TERMS),), source="11 §11.4"),
    ]
    labels = {"food": "alimentos", "material": "materiais", "equipment": "equipamentos", "durable": "bens duráveis", "military": "produtos militares"}
    laws += [LawSpec(f"price_margin_category:{key}", f"Margens de preço: {labels[key]}", (ParamSpec("lower_percent", "decimal", *map(str, market.LOWER_MARGIN_RANGE), str(low)),
                                                                                         ParamSpec("upper_percent", "decimal", *map(str, market.UPPER_MARGIN_RANGE), str(high))), source="GD 2026-12-27 (2.5)")
             for key, (low, high) in market.PRICE_MARGINS.items()]
    laws += [LawSpec(f"{subsidy.LAW}:{key}", f"Subsídio setorial: {labels[key]}", percent(0, 75, 0), source="11 §11.1; 09 §29", newsworthy=True) for key in subsidy.CATEGORIES]
    names = {Area.EDUCATION: "Educação", Area.HEALTH: "Saúde", Area.INFRASTRUCTURE: "Infraestrutura"}
    laws += [LawSpec(f"budget_floor_{area.value}", f"Piso de orçamento: {name}", percent(*budget.FLOOR_RANGE[area], budget.FLOOR_PCT[area]), source="11 §11.2.1")
             for area, name in names.items()]
    titles = {"president": ("Presidente", 50), "governor": ("Governador", 40), "mayor": ("Prefeito", 35), "deputy": ("Deputado", 35)}
    for office, (title, high) in titles.items():
        laws.append(LawSpec(MULTIPLIER_LAW[office], f"Multiplicador salarial: {title}", (ParamSpec("multiplier", "decimal", 1, high, politics.SALARY_MULTIPLIER[office]),),
                            group=WAGES, validators=(lambda v, ctx, o=office: _wages_with(ctx, multipliers={o: v["multiplier"]}),), source="11 §11.2"))
        laws.append(LawSpec(TERM_LAW[office], f"Duração do mandato: {title}", (ParamSpec("months", "int", 2, 8, politics.TERM_MONTHS[office]),), source="11 §11.4"))
    return laws


def _price_families() -> None:
    """Margens por produto e teto de preço (11 §11.1.1; mandato do GD de 2026-12-27, 2.5): uma lei por produto, que nasce sem valor (segue a categoria; sem teto)."""
    from decimal import ROUND_CEILING
    from catalog.models import Product
    from market import params as market, pricing

    def product(key):
        return Product.objects.filter(key=key, base_price__gt=0).first()

    def margin(key):
        p = product(key)
        return None if p is None else LawSpec(f"{pricing.PRODUCT_LAW}:{key}", f"Margens de preço: {p.name}", tuple(
            ParamSpec(name, "decimal", str(low), str(high), None, nullable=True) for name, (low, high) in (("lower_percent", market.LOWER_MARGIN_RANGE), ("upper_percent", market.UPPER_MARGIN_RANGE))),
            source="GD 2026-12-27 (2.5)")

    def ceiling(key):
        p = product(key)
        return None if p is None else LawSpec(f"{pricing.CEILING_LAW}:{key}", f"Teto de preço: {p.name}", (
            ParamSpec("cents", "int", max(1, int((pricing.base_cents(p) * market.CEILING_MIN_SHARE).to_integral_value(rounding=ROUND_CEILING))), MAX_AMOUNT, None, nullable=True),), source="11 §11.1.1")

    keys = lambda: list(Product.objects.filter(base_price__gt=0).order_by("key").values_list("key", flat=True))                                                   # noqa: E731
    catalog.register_family(pricing.PRODUCT_LAW, margin, keys)
    catalog.register_family(pricing.CEILING_LAW, ceiling, keys)


def register() -> None:
    from . import campaigns
    for spec in specs():
        catalog.register_law(spec)
    _price_families()
    campaigns.register_family()
    catalog.register_constitutional_floor("budget_floor_education", "percent", 5)          # 11 §11.5.1
