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


class Facility(str, enum.Enum):
    """19.8: as três melhorias da milícia, pagas pelo banco dela."""
    HQ = "hq"                              # Sede: membros
    ARSENAL = "arsenal"                    # capacidade do inventário
    LOGISTICS = "logistics"                # deslocamento


class RequisitionStatus(str, enum.Enum):
    OPEN = "open"
    CLOSED = "closed"                      # fechada: o fornecedor já separou a mercadoria; falta a entrega
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class OperationKind(str, enum.Enum):
    PEACEFUL = "peaceful"
    VIOLENT = "violent"


class OperationStatus(str, enum.Enum):
    ACTIVE = "active"
    VICTORY = "victory"
    DECISIVE = "decisive_victory"          # 19.39: até a metade do prazo
    REPRESSED = "repressed"                # pacífica: a Supressão chegou ao limite
    DEFEAT = "defeat"                      # o prazo acabou sem o objetivo
    ABANDONED = "abandoned"                # ninguém participando na virada do dia
    WITHDRAWN = "withdrawn"                # o líder desistiu
    SETTLED = "settled"                    # 19.36: o Presidente renunciou; solução política, sem vencedor


WON = frozenset({OperationStatus.VICTORY.value, OperationStatus.DECISIVE.value})


class SideName(str, enum.Enum):
    MILITIA = "militia"
    ARMY = "army"


class ParticipantStatus(str, enum.Enum):
    ACTIVE = "active"                      # comprometido: a caminho ou presente (a presença vem da localização)
    WOUNDED = "wounded"                    # hospitalizado: fora desta ação
    LEFT = "left"
    FINISHED = "finished"                  # a ação acabou
