"""Enumerações do sistema militar (design/19)."""
import enum


class Rank(str, enum.Enum):
    """19.2: exatamente quatro níveis."""
    SOLDIER = "soldier"
    CAPTAIN = "captain"          # no máximo um por cidade
    GENERAL = "general"          # no máximo um por Estado
    MARSHAL = "marshal"          # um no país


class DischargeReason(str, enum.Enum):
    LEFT = "left"                          # pediu para sair
    POLITICAL_OFFICE = "political_office"  # 19.1: sai na posse de um cargo político


class MembershipEnd(str, enum.Enum):
    LEFT = "left"
    REMOVED = "removed"


class LeaderChange(str, enum.Enum):
    FOUNDED = "founded"
    SCENARIO = "scenario"
    TRANSFERRED = "transferred"            # 19.7.2
    SUCCESSOR = "successor"                # 19.37: sucessor designado
    OLDEST_MEMBER = "oldest_member"        # 19.37: sem sucessor, o membro mais antigo
    DORMANT = "dormant"                    # 19.7.1: sem membros; a organização não é dissolvida


class RequestStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"
