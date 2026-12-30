"""
Parâmetros dos Imóveis. O `10` (FINAL — BOT TEST) fixa a estrutura e alguns valores iniciais; o que ele deixa em aberto entra como
`[PROV]` numa tabela auditável (nenhum valor inventado fora daqui).
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, FrozenSet, List, Optional

from companies.constants import CompanyType
from companies.params import ProvisionalRow
from geography.constants import Category

from .constants import BuildingFamily


@dataclass(frozen=True)
class BuildingType:
    key: str
    name: str
    units: int
    qol_bonus: Decimal
    min_stars: int                             # Construtora mínima (10 §6; o mesmo valor está em `companies.params.CONSTRUCTION_PROJECTS`)
    family: BuildingFamily = BuildingFamily.RESIDENTIAL
    level: Optional[int] = None                # só o comercial tem nível (G5): a empresa de N estrelas precisa de nível ≥ N


# 10 §6: "Esses valores são parâmetros iniciais para Bot Test." "~20 unidades" → 20 (aproximação do próprio design).
BUILDING_TYPES: Dict[str, BuildingType] = {b.key: b for b in (
    BuildingType("low_density_simple", "Baixa densidade simples", 1, Decimal("0"), 1),
    BuildingType("low_density_luxury", "Baixa densidade luxo", 1, Decimal("0.3"), 3),
    BuildingType("high_density_simple", "Alta densidade simples", 20, Decimal("0.1"), 2),
    BuildingType("high_density_luxury", "Alta densidade luxo", 20, Decimal("0.4"), 4),
    # G5 (GD 2026-10-29): comercial de nível 1 a 5 (Construtora ≥ max(1, nível − 1): alternativa B, GD 2026-11-27) e industrial único sem nível (Construtora ≥ 2★). Sem unidades nem QoL: não se mora neles.
    *(BuildingType(f"commercial_{n}", f"Comercial nível {n}", 0, Decimal("0"), max(1, n - 1), BuildingFamily.COMMERCIAL, n) for n in range(1, 6)),
    BuildingType("industrial", "Industrial", 0, Decimal("0"), 2, BuildingFamily.INDUSTRIAL, None),
    *(BuildingType(k, n, 0, Decimal("0"), s, BuildingFamily.INSTITUTIONAL, None) for k, n, s in (
        ("public_office", "Prédio administrativo público", 1), ("public_school", "Escola pública", 1), ("public_hospital", "Hospital público", 2))),
)}

# Uso de lote (categoria de zoneamento) de cada família de imóvel: onde a obra pode ser feita (zoneamento, 10 §22).
FAMILY_USE: Dict[BuildingFamily, Category] = {BuildingFamily.RESIDENTIAL: Category.RESIDENTIAL, BuildingFamily.COMMERCIAL: Category.COMMERCIAL,
                                              BuildingFamily.INDUSTRIAL: Category.INDUSTRIAL, BuildingFamily.INSTITUTIONAL: Category.INSTITUTIONAL}

# Prédio que cada tipo de empresa ocupa (10 §16-17; G5): Varejo e Serviços → comercial (nível ≥ estrela); Industrial → industrial (sem nível). Matriz (terreno rural),
# Construtora e Financeira não ocupam prédio. UMA empresa por prédio (G5): a localização já é uma por lote e o lote tem um prédio.
COMPANY_BUILDING_FAMILY: Dict[CompanyType, BuildingFamily] = {CompanyType.RETAIL: BuildingFamily.COMMERCIAL, CompanyType.SERVICES: BuildingFamily.COMMERCIAL,
                                                              CompanyType.INDUSTRIAL: BuildingFamily.INDUSTRIAL}
# G5 (GD 2026-10-29) + alternativa B (GD 2026-11-27; 10 §16): a empresa de 1★ opera em lote autorizado SEM prédio; de 2★ a 5★ precisa de prédio de nível ≥ estrela
# (Industrial: prédio industrial, que não tem nível). Sem isso a primeira Construtora e as primeiras empresas dependeriam umas das outras. Ligado.
REQUIRE_BUILDING_FOR_LOCATION = True
STARS_WITHOUT_BUILDING = 1
# Exigir empresa LOCALIZADA (com prédio) para operar (Varejo vender, Industrial produzir): recomendação 11.1 do design/10a aplicada, DESLIGADO até o cenário do Bot Test
# ter lotes e Construtoras suficientes para a população de bots (ligar é só mudar este valor; o cenário do Bot Test o define).
REQUIRE_LOCATION_TO_OPERATE = False

# 11 §11.3: teto de posse de imóveis (lotes com título) por jogador e por empresa, padrão da lei.
OWNERSHIP_CAP = 10

# Mudança de uso (10 §21; G6, GD 2026-10-29): aprovação AUTOMÁTICA quando o zoneamento e todas as restrições permitem; custo zero configurável até haver regra monetária
# (qualquer valor > 0 é recusado: `24` não tem natureza para ele); aprovador político entra por gancho (`register_use_change_approver`).
USE_CHANGE_FEE_CENTS = 0

# 10 §4.2/§4.3: duração, janela e extensão são "parâmetros do sistema, ajustáveis durante o Bot Test" e o design não dá o número. [PROV]
# (tempo de JOGO em segundos; 1 dia de jogo = 10 min reais no ambiente acelerado do Bot Test, 21 §Relógio)
AUCTION_DURATION_SECONDS = 24 * 3600                       # [PROV] 1 dia de jogo
EXTENSION_WINDOW_SECONDS = 10 * 60                         # [PROV] lance nos últimos 10 min de jogo estende
EXTENSION_SECONDS = 10 * 60                                # [PROV] a extensão soma 10 min ao encerramento
MIN_BID_INCREMENT_CENTS = 1                                # [PROV] "os participantes podem aumentar o valor": qualquer aumento

# 10 §2: "todos os lotes disponíveis para desenvolvimento" são do governo e vão a leilão. Quais categorias: [PROV] — as de uso privado
# (residencial, comercial, industrial) e rural (terreno da Matriz); institucional é de uso público e especial não tem regra no design.
AUCTIONABLE_CATEGORIES: FrozenSet[Category] = frozenset({Category.RESIDENTIAL, Category.COMMERCIAL, Category.INDUSTRIAL, Category.RURAL})

# Localização de empresas (10 §29; 08 §8, §9, §12): o uso de lote que cada tipo de empresa exige. Matriz → rural (08 §12), Industrial → industrial
# (08 §9 "devem utilizar esses lotes"), Varejo → comercial (08 §8; 10 §16 "especialmente o Varejo"), Serviços → comercial (08 §8 "varejo e serviços
# utilizarão esses lotes quando sua atividade exigir"; o design não diz QUAIS serviços exigem: [PROV] todos podem). Construtora e Financeira: o design
# não define localização (a Construtora constrói no lote que possui, 10 §28) → não localizáveis nesta etapa. Veja `design/10a` §9, J2.
COMPANY_SITE_USE: Dict[CompanyType, Category] = {
    CompanyType.MATRIX: Category.RURAL,
    CompanyType.INDUSTRIAL: Category.INDUSTRIAL,
    CompanyType.RETAIL: Category.COMMERCIAL,
    CompanyType.SERVICES: Category.COMMERCIAL,
}

# Terreno rural (02 §2.1; 08 §12; design/10a G12). REGRA A (GD 2026-10-27; lote com depósito confirmado em 2026-10-29), substituível pela opção B (tipo de terreno gerado
# por lote) sem mexer nos consumidores: só `properties.sites.terrain_of` muda.
#   - produto COMUM = matéria-prima de Agropecuária ou Extrativismo SEM recurso espacial (Trigo, Madeira, Pedra...): qualquer lote rural o sustenta;
#   - produto de DEPÓSITO = o que tem recurso espacial (petróleo e os 9 minerais): só o lote que tem o depósito o sustenta.
# `DEPOSIT_LOTS_ALSO_COMMON`: o lote COM depósito também sustenta os produtos comuns? True (GD): 08 §12 diz que o lote rural permite as três áreas e
# o depósito apenas define QUAL recurso espacial há (não os escolhe o jogador). CONFIRMADO pelo GD em 2026-10-29: o depósito acrescenta, não substitui.
TERRAIN_RULE = "G12-A"
DEPOSIT_LOTS_ALSO_COMMON = True

# Avaliação de lote (D-12, GD 2026-12-24: "avaliação parametrizada do imóvel com as edificações atuais"). A estrutura é a decisão; os números são `[PROV]`, na moeda do salário mínimo da
# lei em vigor, para acompanharem a economia: um lote residencial vazio vale 20 dias de salário mínimo (R$ 1.000 no padrão), e uma obra vale os trabalhos que exige.
VALUATION_WINDOW_SECONDS = 90 * 86_400
VALUATION_MIN_DEALS = 3
LAND_VALUE_WAGE_DAYS: Dict[str, int] = {Category.RESIDENTIAL.value: 20, Category.COMMERCIAL.value: 40, Category.INDUSTRIAL.value: 60, Category.RURAL.value: 40,
                                        Category.INSTITUTIONAL.value: 40, Category.SPECIAL.value: 40}
DEPOSIT_VALUE_WAGE_DAYS = 200
VALUATION_WORKS_PER_WAGE_DAY = 10

# IPTU (R-04, mandato do GD de 2026-12-30). A faixa e o padrão são do 11 §11.3; o período e o interruptor são [PROV].
PROPERTY_TAX_ENABLED = False
PROPERTY_TAX_PERCENT, PROPERTY_TAX_RANGE = Decimal("1"), (0, 50)
PROPERTY_TAX_PERIOD_DAYS = 30

# Reajuste do aluguel na renovação (R-05; 11 §11.3: 0% a 30%, padrão 10%). Só contrato que durou `RENT_ADJUSTMENT_MIN_DAYS` dias pode subir de preço ao ser renovado: sem isto, renovar todo dia somaria
# um reajuste por dia. A renovação se combina nos últimos `RENT_RENEWAL_WINDOW_DAYS` dias.
RENT_ADJUSTMENT_PERCENT, RENT_ADJUSTMENT_RANGE = Decimal("10"), (0, 30)
RENT_ADJUSTMENT_MIN_DAYS = 30
RENT_RENEWAL_WINDOW_DAYS = 15

# Aluguel comercial (R-08): prédio que uma empresa pode alugar, um inquilino por prédio. Residencial é só de quem mora.
COMPANY_TENANT_FAMILIES: FrozenSet[BuildingFamily] = frozenset({BuildingFamily.COMMERCIAL, BuildingFamily.INDUSTRIAL})

SOURCE = "10 FINAL; valores [PROV]"
GD4 = "mandato do GD de 2026-12-30"
VALUATION_SOURCE = "D-12, GD 2026-12-24 [PROV]"


def provisional_table() -> List[ProvisionalRow]:
    return [
        ProvisionalRow("properties", "property_tax_enabled", str(PROPERTY_TAX_ENABLED), "IPTU cobrado no jogo (a lei existe mesmo desligado)", f"R-04, {GD4}"),
        ProvisionalRow("properties", "property_tax_period_days", str(PROPERTY_TAX_PERIOD_DAYS), "de quantos em quantos dias o IPTU é cobrado", f"R-04, {GD4}"),
        ProvisionalRow("properties", "rent_adjustment_min_days", str(RENT_ADJUSTMENT_MIN_DAYS), "duração mínima do contrato para o aluguel poder subir na renovação", f"R-05, {GD4}"),
        ProvisionalRow("properties", "rent_renewal_window_days", str(RENT_RENEWAL_WINDOW_DAYS), "dias antes do fim em que a renovação pode ser proposta", f"R-05, {GD4}"),
        ProvisionalRow("properties", "company_tenant_families", ", ".join(sorted(f.value for f in COMPANY_TENANT_FAMILIES)), "prédios que uma empresa pode alugar", f"R-08, {GD4}"),
        ProvisionalRow("properties", "valuation_window_seconds", str(VALUATION_WINDOW_SECONDS), "negócios comparáveis considerados na avaliação", VALUATION_SOURCE),
        ProvisionalRow("properties", "valuation_min_deals", str(VALUATION_MIN_DEALS), "negócios comparáveis mínimos (lotes distintos) para a mediana valer", VALUATION_SOURCE),
        *(ProvisionalRow("properties", f"land_value_wage_days.{k}", str(v), "valor do terreno vazio em dias de salário mínimo", VALUATION_SOURCE) for k, v in sorted(LAND_VALUE_WAGE_DAYS.items())),
        ProvisionalRow("properties", "deposit_value_wage_days", str(DEPOSIT_VALUE_WAGE_DAYS), "acréscimo por depósito mineral ou de petróleo", VALUATION_SOURCE),
        ProvisionalRow("properties", "valuation_works_per_wage_day", str(VALUATION_WORKS_PER_WAGE_DAY), "trabalhos de obra que equivalem a um dia de salário mínimo", VALUATION_SOURCE),
        ProvisionalRow("properties", "auction_duration_seconds", str(AUCTION_DURATION_SECONDS),
                       "duração do leilão (10 §4.2 'parâmetro do sistema'; o número não existe no design)", SOURCE),
        ProvisionalRow("properties", "extension_window_seconds", str(EXTENSION_WINDOW_SECONDS),
                       "janela do fim em que um lance estende o leilão (10 §4.3)", SOURCE),
        ProvisionalRow("properties", "extension_seconds", str(EXTENSION_SECONDS), "tempo somado ao encerramento (10 §4.3)", SOURCE),
        ProvisionalRow("properties", "min_bid_increment_cents", str(MIN_BID_INCREMENT_CENTS),
                       "aumento mínimo sobre o lance atual (10 §4.1: 'podem aumentar o valor')", SOURCE),
        ProvisionalRow("properties", "auctionable_categories", ",".join(sorted(c.value for c in AUCTIONABLE_CATEGORIES)),
                       "categorias de lote que o governo leiloa (10 §2 'disponíveis para desenvolvimento')", SOURCE),
        *(ProvisionalRow("properties", f"building.{b.key}", f"family={b.family.value};level={b.level};units={b.units};qol={b.qol_bonus};min_stars={b.min_stars}",
                         ("imóvel residencial (10 §6; 'parâmetros iniciais para Bot Test'; ~20 → 20)" if b.family is BuildingFamily.RESIDENTIAL
                          else "G5 (GD 2026-10-29): comercial nível 1–5 / industrial único; Construtora ≥ nível (industrial 2★)"),
                         "10 §6" if b.family is BuildingFamily.RESIDENTIAL else "GD 2026-10-29", status="GD")
          for b in BUILDING_TYPES.values()),
        ProvisionalRow("properties", "require_building_for_location", str(REQUIRE_BUILDING_FOR_LOCATION),
                       "a empresa de N estrelas precisa de prédio de nível ≥ N para se localizar (G5)", "GD 2026-10-29", status="GD"),
        ProvisionalRow("properties", "require_location_to_operate", str(REQUIRE_LOCATION_TO_OPERATE),
                       "exigir empresa localizada para vender/produzir: desligado até o cenário do Bot Test ter lotes e Construtoras (design/10a §11.1)", "design/10a §11.1",
                       status="PROV"),
        ProvisionalRow("properties", "use_change_fee_cents", str(USE_CHANGE_FEE_CENTS),
                       "custo da mudança de uso: zero e configurável; > 0 recusado até haver natureza no 24 (G6)", "GD 2026-10-29", status="GD"),
        ProvisionalRow("properties", "terrain.rule", TERRAIN_RULE, "lote rural sem depósito sustenta Agro + Extrativismo não-petróleo (G12, opção A); "
                       "provedor de terreno substituível pela opção B", "02 §2.1; 08 §12; GD 2026-10-27", status="GD"),
        ProvisionalRow("properties", "terrain.deposit_lots_also_common", str(DEPOSIT_LOTS_ALSO_COMMON),
                       "lote com depósito também sustenta os produtos comuns; o depósito ACRESCENTA, não substitui (G12, GD 2026-10-29)", "GD 2026-10-29", status="GD"),
        *(ProvisionalRow("properties", f"company_site_use.{t.value}", c.value,
                         "uso de lote exigido para a empresa se localizar (08 §8, §9, §12)" + ("; quais Serviços exigem local é [PROV]" if t is CompanyType.SERVICES else ""),
                         "08 FINAL; 10 §29", status="PROV" if t is CompanyType.SERVICES else "GD")
          for t, c in COMPANY_SITE_USE.items()),
    ]
