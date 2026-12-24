"""Vocabulário da falência e da liquidação (design/25 §25.5-25.7)."""
import enum

REFERENCE_KIND = "liquidation"


class BankruptcyStatus(str, enum.Enum):
    LIQUIDATING = "liquidating"
    CLOSED = "closed"


class AssetKind(str, enum.Enum):
    STOCK = "stock"                    # todas as unidades de UM produto do estoque da empresa
    PROPERTY = "property"              # um lote, com o imóvel que houver nele


class LotStatus(str, enum.Enum):
    OPEN = "open"                      # em leilão, na fase `tranche`
    SOLD = "sold"
    PUBLIC = "public"                  # não vendido: Município (imóvel) ou estoque da União (produto), F3
