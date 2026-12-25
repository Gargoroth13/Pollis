import enum


class PublicStockOperation(str, enum.Enum):
    CONTRACT = "contract"          # entra: entrega de um contrato governamental
    SCENARIO = "scenario"          # entra: dotação explícita do cenário (19 §19.6, §19.46)
    LIQUIDATION = "liquidation"    # entra: sobra da liquidação de uma falida, sem compensação (25 F3)
    TO_SCHOOL = "to_school"        # sai: Materiais escolares levados a uma escola pública (03 §8)
