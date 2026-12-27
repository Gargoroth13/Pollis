import enum


class PublicStockOperation(str, enum.Enum):
    CONTRACT = "contract"          # entra: entrega de um contrato governamental
    SCENARIO = "scenario"          # entra: dotação explícita do cenário (19 §19.6, §19.46)
    LIQUIDATION = "liquidation"    # entra: sobra da liquidação de uma falida, sem compensação (25 F3)
    EMERGENCY = "emergency"        # entra: compra emergencial no Varejo (3.3 do mandato de 2026-12-27)
    MEAL = "meal"                  # sai: refeição servida a um internado
    REQUISITION = "requisition"    # entra: entrega de uma Requisição Especial da milícia (19 §19.11)
    MILITIA_OUTPUT = "militia_out" # entra: produto feito por um membro da milícia (19 §19.10)
    MILITIA_INPUT = "militia_in"   # sai: insumo da receita improvisada
    MOBILIZED = "mobilized"        # sai: equipamento levado a uma ação; nunca volta (19 §19.29)
    TO_SCHOOL = "to_school"        # sai: Materiais escolares levados a uma escola pública (03 §8)
