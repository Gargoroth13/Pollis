"""
Parâmetros `[PROV]` das Empresas (GD 2026-10-14, Q3): valores iniciais calibráveis, em tabela AUDITÁVEL. O design (02 §14, §22)
define a ESTRUTURA e manda manter os números parametrizados.

Estrelas: toda empresa nasce com 1★ `[PROV]` e sobe por melhorias compradas com o caixa (GD 2026-10-19, `02` §25.1). A
progressão está na proposta `design/02a-estrelas-PROPOSTA.md` e NÃO é implementada antes de aprovada.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, FrozenSet, List

from ledger.money import from_reais
from skills.constants import Skill

from .constants import CompanyType, PositionKind

SOURCE = "GD 2026-10-14 Q3 [PROV]"

UPGRADE_COST_RATE = {2: Decimal("0.5"), 3: Decimal(1), 4: Decimal(2), 5: Decimal(4)}      # D-01 (GD 2026-12-24) [PROV]: fração do custo de fundação para CHEGAR à estrela
INITIAL_STARS = 1        # estrela de uma empresa recém-fundada (02 §14; GD 2026-10-19: 1★ [PROV])

# --- salário (01 §1.7; 11 §11.1.0) -------------------------------------------------------------------------------------
# Padrões das LEIS PARAMÉTRICAS (11 §11.1): valem enquanto não houver lei em vigor sobre o tema. Quem aplica lê por `legal`, nunca daqui.
MIN_WAGE_PER_DAY_CENTS = from_reais(50)           # 11 §11.1: salário mínimo, padrão R$ 50/dia
WAGE_CEILING_PER_DAY_CENTS = None                  # 11 §11.1: teto salarial T, padrão "sem teto" (None ≠ 0)
INCOME_TAX_RATE = Decimal("0.05")                  # 11 §11.1: imposto de renda sobre salários pagos, padrão 5%
MAX_COMPANIES_OF_TYPE = 1                          # 11 §11.1: regulação antitruste, padrão 1 empresa do mesmo tipo por proprietário

# --- skill relevante por cargo (01 §1.8: "a distribuição exata dos cargos entre as três skills será refinada" em Empresas) --
# [PROV]: Físico = operação/produção; Inteligência = cargos intelectuais, gestão (Dono) e jurídico; Carisma = vendas.
RELEVANT_SKILL: Dict[PositionKind, Skill] = {
    PositionKind.OWNER: Skill.INTELLIGENCE,
    PositionKind.WORKER: Skill.PHYSICAL,
    PositionKind.ENGINEER: Skill.INTELLIGENCE,
    PositionKind.LAWYER: Skill.INTELLIGENCE,
    PositionKind.SALESPERSON: Skill.CHARISMA,
    PositionKind.TEACHER: Skill.INTELLIGENCE,
    PositionKind.ADMINISTRATOR: Skill.INTELLIGENCE,
    PositionKind.ECONOMIST: Skill.INTELLIGENCE,
    PositionKind.ARCHITECT: Skill.INTELLIGENCE,
}

# --- cargos que cada tipo de empresa pode abrir [PROV] (02 §11.2: funcionários do Varejo vendem; §9: suporte em geral) ------
_SUPPORT = frozenset({PositionKind.ENGINEER, PositionKind.LAWYER, PositionKind.ADMINISTRATOR})
HIRABLE_KINDS: Dict[CompanyType, FrozenSet[PositionKind]] = {
    CompanyType.RETAIL: frozenset({PositionKind.SALESPERSON}) | _SUPPORT,
    CompanyType.SERVICES: frozenset({PositionKind.WORKER}) | _SUPPORT,
    CompanyType.MATRIX: frozenset({PositionKind.WORKER}) | _SUPPORT,
    CompanyType.INDUSTRIAL: frozenset({PositionKind.WORKER}) | _SUPPORT,
    CompanyType.CONSTRUCTION: frozenset({PositionKind.WORKER, PositionKind.ARCHITECT}) | _SUPPORT,
    CompanyType.FINANCIAL: frozenset({PositionKind.WORKER, PositionKind.ECONOMIST}) | _SUPPORT,
    CompanyType.SCHOOL: frozenset({PositionKind.TEACHER, PositionKind.LAWYER, PositionKind.ADMINISTRATOR}),
}


# --- produção (02 §5-8, §13, §18, §22: "valores calibrados principalmente através dos testes com bots") ----------------------
# Todos `[PROV]` (GD 2026-10-14, Q3): estrutura do design, números calibráveis. A progressão de estrelas está em `design/02a`.
PRODUCING_TYPES = frozenset({CompanyType.MATRIX, CompanyType.INDUSTRIAL})     # 02 §2.1-2.2; Construtora: obra (P1.04e)
UNITS_PER_WORK_BASE = Decimal(1)                 # 02 §7: skill 1 e especialização 0 → ~1 unidade por trabalho
SKILL_PRODUCTION_PER_LEVEL = Decimal("0.02")     # curva `linear_prov`: fator = 1 + nível × 0,02 (01 §1.6: relação em aberto)
SPECIALIZATION_PRODUCTION_PER_POINT = Decimal("0.01")   # fator = 1 + especialização × 0,01 (02 §7, §13)
PRODUCTION_CURVE = "linear_prov"                 # usada quando o balanceamento de Skills não define outra (≠ "none")
STARS = (1, 2, 3, 4, 5)
STOCK_CAPACITY_PER_STAR = {n: 500 * n for n in STARS}      # 02 §11.1, §22: unidades de estoque por estrela
QUALITY_CAP_PER_STAR = {n: Decimal(100 * n) for n in STARS}    # 02 §8, §18: teto de qualidade, na escala dos níveis de skill
SETUP_SECONDS = 6 * 3600                         # 02 §5.3: setup "significativamente menor que o cooldown"
COOLDOWN_SECONDS = 7 * 86_400                    # 02 §5.3: "aproximadamente uma semana"
PRODUCTION_CHANGE_FEE_RATE = Decimal("0.01")     # D-03 (GD 2026-12-24) [PROV]: 1% do custo de fundação por troca efetiva de produto
# Destino da taxa: o Município onde a empresa opera (P-01, GD 2026-12-27).
OWNER_PAY_REACTIVATION_SECONDS = 7 * 86_400      # P-04 (GD 2026-12-27): prazo mínimo entre renunciar e reativar a remuneração do Dono


# --- cargos de suporte (02 §9, §22) `[PROV]` ------------------------------------------------------------------------------------
# Engenheiro: cada trabalho soma `ENGINEER_BONUS_PER_WORK × fator de skill × fator de especialização` ao bônus do DIA da empresa;
# a produção por trabalho de cada funcionário de produção é multiplicada por `1 + bônus do dia` (o bônus reinicia a cada dia).
# Calibração (alvo de balanceamento do 02 §9.1, "~2,5× da produção base"): empresa 5★ com 5 Engenheiros, 5 trabalhos cada (uma
# barra de Energia = 100/20), skill no nível máximo (fator 3) e sem especialização → 25 × 0,02 × 3 = 1,5 → 2,5×.
# Advogado: mesma forma; a soma diária REDUZ o multiplicador de risco de Burnout dos funcionários (1 − redução, piso 1% em `players`).
ENGINEER_BONUS_PER_WORK = Decimal("0.02")
LAWYER_REDUCTION_PER_WORK = Decimal("0.02")
# Administrador e Economista (GD 2026-12-27, 4.5): cada Trabalhar soma à capacidade administrativa C do DIA (25 §25.1), em funcionários. O Economista só existe na Financeira. [PROV]
ADMINISTRATOR_CAPACITY_PER_WORK = Decimal("0.5")
ECONOMIST_CAPACITY_PER_WORK = Decimal(1)
# Diploma do DONO: Administração em qualquer empresa; Economia na Financeira. Multiplica C; os dois juntos se somam. [PROV]
OWNER_DIPLOMA_CAPACITY = Decimal("0.25")
SUPPORT_LIMIT_PER_STAR = {n: n for n in STARS}      # 02 §9: "limitada pela estrela" (02a §2.3: Engenheiros/Advogados = estrela)
LAWYER_SPECIALIZATION_KEY = "support:lawyer"         # 02 §13: o Advogado se especializa na própria atividade


# --- Varejo: capacidade de venda (02 §11) `[PROV]` ----------------------------------------------------------------------------
# Cada Trabalhar do vendedor soma `SALES_CAPACITY_PER_WORK × fator de skill (Carisma) × fator de especialização` à capacidade de
# venda do DIA da empresa (unidades). Uma venda consome 1 unidade de estoque E 1 de capacidade. O estoque (500 × ★) é maior que a
# capacidade potencial de um vendedor num dia (5 trabalhos × 10 × fator de skill ≤ 3 = 150), como o §11.2 pede.
SALES_CAPACITY_PER_WORK = Decimal(10)
# Capacidade AUTOMÁTICA da loja (P-15, GD 2026-12-27): existe sem Vendedor e com o Dono fora do país; muito limitada; cresce com as estrelas. Referência da calibração: um Vendedor
# iniciante faz 50 por dia (5 trabalhos × 10); a loja sozinha vende 10% disso por estrela.
AUTOMATIC_SALES_PER_STAR = {n: 5 * n for n in STARS}
SALES_SPECIALIZATION_KEY = "retail:sales"             # 02 §13: o vendedor se especializa na própria atividade


# --- Construtora: obra (02 §12; 10 §6) -------------------------------------------------------------------------------------
# Projetos: tipos de imóvel residencial e a Construtora mínima (10 §6, "parâmetros iniciais para Bot Test"). `work_units` `[PROV]` =
# quantos Trabalhar de eficiência base completam a obra; o progresso por trabalho é `100 / work_units × skill × especialização ×
# (1 + bônus do Engenheiro)` (02 §12: "pode depender de skill, especialização, funcionários, Engenheiro").
@dataclass(frozen=True)
class ConstructionProject:
    key: str
    name: str
    min_stars: int          # 10 §6
    work_units: int         # [PROV]


# Obras de alto padrão: exigem Arquiteto (GD 2026-12-27, 4.5). Quais são: [PROV], as residenciais de luxo.
ARCHITECT_PROJECTS = frozenset({"low_density_luxury", "high_density_luxury"})

CONSTRUCTION_PROJECTS = {p.key: p for p in (
    ConstructionProject("low_density_simple", "Baixa densidade simples", 1, 50),
    ConstructionProject("high_density_simple", "Alta densidade simples", 2, 400),
    ConstructionProject("low_density_luxury", "Baixa densidade luxo", 3, 100),
    ConstructionProject("high_density_luxury", "Alta densidade luxo", 4, 600),
    # G5 (GD 2026-10-29): prédio comercial de nível 1 a 5, a Construtora precisa de estrela ≥ max(1, nível − 1) (alternativa B, GD 2026-11-27; 10 §16); trabalhos para concluir dobram a
    # cada nível a partir do residencial simples (50/100/200/400/800: recomendação de §11.2 aplicada pelo GD). Industrial: tipo único, sem nível, Construtora ≥ 2★,
    # 200 trabalhos (§11.4).
    *(ConstructionProject(f"commercial_{n}", f"Comercial nível {n}", max(1, n - 1), 50 * 2 ** (n - 1)) for n in range(1, 6)),
    ConstructionProject("industrial", "Industrial", 2, 200),
    # Prédios públicos (10 §18-19; 09 §14): só existem por obra pública. "Oportunidade de entrada para construtoras menores": estrela mínima baixa. Números `[PROV]` (GD 2026-10-14, Q3).
    ConstructionProject("public_office", "Prédio administrativo público", 1, 100),
    ConstructionProject("public_school", "Escola pública", 1, 200),
    ConstructionProject("public_hospital", "Hospital público", 2, 400),
    # Ampliação de escola (GD 2026-12-27, 4.9): só por contratação da escola (`schools.expansion`), sem lote. [PROV]
    *(ConstructionProject(f"school_expansion_{n}", f"Ampliação de escola para {n}★", max(1, n - 1), 100 * 2 ** (n - 2)) for n in range(2, 6)),
)}

# Materiais da obra (D-04; design/10b, aprovado provisoriamente pelo GD em 2026-12-27). A obra guarda ao começar a conta de materiais (`ConstructionJob.materials`: unidades por 10 Trabalhos ×
# trabalhos ÷ 10) e retira do estoque da Construtora, a cada Trabalho, a parte proporcional ao progresso: o total retirado é sempre ⌈total × progresso⌉, então a soma fecha exata. Faltando material, a
# obra avança só até onde o estoque cobre e depois para (`CONSTRUCTION_NO_MATERIALS`) antes de gastar Energia. Sem ciclo: Cimento e Madeira saem de empresas de 1★, o Aço (2★) só entra em prédio que a
# Indústria 2★ não exige, e Materiais de Construção (3★) só nos de luxo e comerciais 4 e 5 (`simulations/materials.py` confere contra o catálogo em vigor).
CONSTRUCTION_CONSUMES_MATERIALS = True
_BASE, _STRUCTURAL, _FINISHED = {"cement": 1, "wood": 1}, {"cement": 1, "steel": 1, "wood": 1}, {"construction_materials": 1}
CONSTRUCTION_MATERIALS_PER_10_WORKS: Dict[str, Dict[str, int]] = {
    "low_density_simple": _BASE, "commercial_1": _BASE, "public_office": _BASE, "public_school": _BASE, "commercial_2": _BASE, "industrial": _BASE, "school_expansion_2": _BASE,
    "high_density_simple": _STRUCTURAL, "public_hospital": _STRUCTURAL, "commercial_3": _STRUCTURAL, "school_expansion_3": _STRUCTURAL,
    "low_density_luxury": _FINISHED, "high_density_luxury": _FINISHED, "commercial_4": _FINISHED, "commercial_5": _FINISHED, "school_expansion_4": _FINISHED, "school_expansion_5": _FINISHED,
}


# --- capacidade administrativa e situação financeira (design/25; GD 2026-11-27) `[PROV]` ---------------------------------------
ADMIN_CAPACITY_PER_STAR = {1: 10, 2: 20, 3: 40, 4: 80, 5: 160}       # 25 §25.1: C por estrela; E = min(1, √(C/N))
INSOLVENCY_AFTER_SECONDS = 3 * 86_400                                 # 25 §25.2: inadimplência persistente → insolvente
RECOVERY_AFTER_SECONDS = 7 * 86_400                                   # 25 §25.2: fase de recuperação financeira
BANKRUPTCY_AFTER_SECONDS = 30 * 86_400                                # 25 §25.2: falência
PROFIT_PAYROLL_RESERVE_DAYS = 7                                       # 02 complemento D: dias de folha potencial preservados ao distribuir lucro
HIRING_PAYROLL_DAYS = 1                                               # 25 §25.3: dias de folha potencial exigidos ao contratar


@dataclass(frozen=True)
class ProvisionalRow:
    scope: str
    parameter: str
    value: str
    rule: str
    source: str
    status: str = "PROV"


def provisional_table() -> List[ProvisionalRow]:
    rows = [*(ProvisionalRow("companies", f"upgrade_cost_rate.{n}", str(r), "fração do custo de fundação para chegar à estrela (D-01)", "GD 2026-12-24 [PROV]") for n, r in UPGRADE_COST_RATE.items()),
            ProvisionalRow("companies", "initial_stars", str(INITIAL_STARS),
                           "estrela inicial; progressão por melhorias pagas pelo caixa (02 §25.1; proposta em 02a)", SOURCE)]
    rows.append(ProvisionalRow("companies", "min_wage_per_day_cents", str(MIN_WAGE_PER_DAY_CENTS),
                               "W: padrão da lei de salário mínimo (11 §11.1) até o sistema de leis existir", "11 §11.1 padrão"))
    rows.append(ProvisionalRow("companies", "wage_ceiling_per_day_cents", "None",
                               "T: padrão 'sem teto' (11 §11.1); None não é zero", "11 §11.1 padrão"))
    rows.append(ProvisionalRow("companies", "max_companies_of_type", str(MAX_COMPANIES_OF_TYPE), "antitruste: padrão da lei (11 §11.1)", "11 §11.1 padrão"))
    rows.append(ProvisionalRow("companies", "income_tax_rate", str(INCOME_TAX_RATE),
                               "IR sobre salário pago (11 §11.1) até o sistema de leis existir", "11 §11.1 padrão"))
    for name, value, rule in (
            ("production.producing_types", ",".join(sorted(t.value for t in PRODUCING_TYPES)), "tipos que escolhem produto (02 §5)"),
            ("production.units_per_work_base", str(UNITS_PER_WORK_BASE), "unidades por trabalho com skill 1 e especialização 0 (02 §7)"),
            ("production.skill_per_level", str(SKILL_PRODUCTION_PER_LEVEL), "curva linear de skill → produção (01 §1.6 em aberto)"),
            ("production.specialization_per_point", str(SPECIALIZATION_PRODUCTION_PER_POINT), "especialização → produção (02 §7)"),
            ("production.curve", PRODUCTION_CURVE, "curva de skill usada se o balanceamento de Skills estiver em 'none'"),
            ("stock.capacity_per_star", ",".join(f"{n}:{v}" for n, v in STOCK_CAPACITY_PER_STAR.items()),
             "estoque máximo (unidades) por estrela (02 §11.1)"),
            ("quality.cap_per_star", ",".join(f"{n}:{v}" for n, v in QUALITY_CAP_PER_STAR.items()),
             "teto de qualidade por estrela (02 §8, §18)"),
            ("production.setup_seconds", str(SETUP_SECONDS), "setup ao trocar de produto (02 §5.3)"),
            ("production.cooldown_seconds", str(COOLDOWN_SECONDS), "cooldown entre trocas (02 §5.3)"),
            ("production.owner_pay_reactivation_seconds", str(OWNER_PAY_REACTIVATION_SECONDS), "prazo entre renunciar e reativar a remuneração do Dono (P-04, GD 2026-12-27)"),
            ("production.change_fee_rate", str(PRODUCTION_CHANGE_FEE_RATE), "taxa por troca efetiva de produto, sobre o custo de fundação (D-03), ao Município onde a empresa opera (P-01)")):
        rows.append(ProvisionalRow("companies", name, value, rule, SOURCE))
    for name, value, rule in (
            ("support.engineer_bonus_per_work", str(ENGINEER_BONUS_PER_WORK), "bônus diário de produção por trabalho de Engenheiro (02 §9.1)"),
            ("support.lawyer_reduction_per_work", str(LAWYER_REDUCTION_PER_WORK), "redução diária do risco de Burnout por trabalho de Advogado (02 §9.2)"),
            ("support.limit_per_star", ",".join(f"{n}:{v}" for n, v in SUPPORT_LIMIT_PER_STAR.items()),
             "máximo de vagas de Engenheiro e de Advogado por estrela (02 §9; 02a §2.3)"),
            ("construction.architect_projects", ",".join(sorted(ARCHITECT_PROJECTS)), "obras de alto padrão que exigem Arquiteto (4.5)"),
            ("support.administrator_capacity_per_work", str(ADMINISTRATOR_CAPACITY_PER_WORK), "funcionários a mais que a empresa administra no dia, por trabalho de Administrador (4.5)"),
            ("support.economist_capacity_per_work", str(ECONOMIST_CAPACITY_PER_WORK), "idem, Economista, só na Financeira (4.5)"),
            ("support.owner_diploma_capacity", str(OWNER_DIPLOMA_CAPACITY), "capacidade administrativa a mais do Dono formado (4.5)"),
            ("support.lawyer_specialization_key", LAWYER_SPECIALIZATION_KEY, "chave de especialização do Advogado (02 §13)")):
        rows.append(ProvisionalRow("companies", name, value, rule, SOURCE))
    rows.append(ProvisionalRow("companies", "retail.sales_capacity_per_work", str(SALES_CAPACITY_PER_WORK),
                               "capacidade de venda (unidades) por Trabalhar de vendedor, antes de skill e especialização (02 §11.2)", SOURCE))
    rows.append(ProvisionalRow("companies", "retail.automatic_sales_per_star", ",".join(f"{n}:{v}" for n, v in AUTOMATIC_SALES_PER_STAR.items()),
                               "unidades por dia que a loja vende sem Vendedor nenhum (P-15)", "GD 2026-12-27 [PROV]"))
    rows.append(ProvisionalRow("companies", "retail.sales_specialization_key", SALES_SPECIALIZATION_KEY,
                               "chave de especialização do vendedor (02 §13)", SOURCE))
    for project in CONSTRUCTION_PROJECTS.values():
        gd = project.key.startswith("commercial_") or project.key == "industrial"
        rows.append(ProvisionalRow("companies", f"construction.{project.key}", f"stars>={project.min_stars};work_units={project.work_units}",
                                   "GD 2026-11-27: estrela da Construtora ≥ max(1, nível − 1); G5 (GD 2026-10-29): trabalhos 50·2^(n-1); industrial 2★/200" if gd else
                                   "estrela mínima: 10 §6 (inicial para Bot Test); trabalhos para concluir: [PROV] (02 §12)", "GD 2026-10-29; 10a §11" if gd else SOURCE,
                                   status="GD" if gd else "PROV"))
    rows.append(ProvisionalRow("companies", "construction.consumes_materials", str(CONSTRUCTION_CONSUMES_MATERIALS), "obra consome materiais, na proporção do progresso", "GD 2026-12-27", status="GD"))
    for key, bill in CONSTRUCTION_MATERIALS_PER_10_WORKS.items():
        rows.append(ProvisionalRow("companies", f"construction.materials.{key}", ",".join(f"{m}:{q}" for m, q in bill.items()), "unidades por 10 trabalhos da obra", "design/10b; GD 2026-12-27 [PROV]"))
    for name, value, rule in (
            ("administration.capacity_per_star", ",".join(f"{n}:{v}" for n, v in ADMIN_CAPACITY_PER_STAR.items()),
             "capacidade administrativa C; eficiência min(1, √(C/N)) (25 §25.1)"),
            ("finance.insolvency_after_seconds", str(INSOLVENCY_AFTER_SECONDS), "inadimplência persistente → insolvente (25 §25.2)"),
            ("finance.recovery_after_seconds", str(RECOVERY_AFTER_SECONDS), "→ recuperação financeira (25 §25.2)"),
            ("finance.bankruptcy_after_seconds", str(BANKRUPTCY_AFTER_SECONDS), "→ falência (25 §25.2)"),
            ("finance.profit_payroll_reserve_days", str(PROFIT_PAYROLL_RESERVE_DAYS), "folha potencial preservada ao distribuir lucro (02 D)"),
            ("finance.hiring_payroll_days", str(HIRING_PAYROLL_DAYS), "dias de folha potencial em caixa ao contratar (25 §25.3)")):
        rows.append(ProvisionalRow("companies", name, value, rule, "GD 2026-11-27; design/25 [PROV]"))
    for kind in PositionKind:
        rows.append(ProvisionalRow("companies", f"relevant_skill.{kind.value}", RELEVANT_SKILL[kind].value,
                                   "skill relevante do cargo para S (01 §1.7-1.8): distribuição refinada em Empresas", SOURCE))
    for ctype in CompanyType:
        rows.append(ProvisionalRow("companies", f"hirable_kinds.{ctype.value}",
                                   ",".join(sorted(k.value for k in HIRABLE_KINDS[ctype])),
                                   "cargos que a empresa pode abrir no mural (02 §9, §11.2)", SOURCE))
    return rows
