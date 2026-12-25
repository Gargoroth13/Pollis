"""Parâmetros das compras públicas. O teto do preço usa a mesma margem limitada das obras (`works.params.MARGIN`, 10 §19 [PROV])."""
from budget.constants import Area, Level
from schools.constants import MATERIALS_PRODUCT

# O que cada nível pode comprar: só o que tem uso definido para ele. O Exército é federal (19 §19.1.1, §19.11 Fluxo B); a escola pública é do Município (09 §4).
BUYS = {
    Level.UNION: {"military_weapons": Area.MILITARY, "military_armor": Area.MILITARY, "military_medical_kits": Area.MILITARY},
    Level.STATE: {},
    Level.MUNICIPALITY: {MATERIALS_PRODUCT: Area.EDUCATION},
}
