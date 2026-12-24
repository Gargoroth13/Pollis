"""Vocabulário da Política (design/06)."""
import enum


class Office(str, enum.Enum):
    PRESIDENT = "president"
    GOVERNOR = "governor"
    MAYOR = "mayor"
    DEPUTY = "deputy"


EXECUTIVE = frozenset({Office.PRESIDENT, Office.GOVERNOR, Office.MAYOR})


class MandateKind(str, enum.Enum):
    ELECTED = "elected"                    # eleição regular: mandato estatutário completo
    EXTRAORDINARY = "extraordinary"        # eleição extraordinária: só o restante do mandato original (06.26)
    SUCCESSION = "succession"              # substituto indicado: só o restante (06.24)
    DEPOSITION = "deposition"              # líder da milícia vencedora: novo mandato completo, sem crédito de experiência (06.25)
    SCENARIO = "scenario"                  # governo já em exercício no início do cenário (09 §37; 21): explícito e auditável


class EndReason(str, enum.Enum):
    COMPLETED = "completed"                # terminou o mandato (e o sucessor tomou posse)
    RESIGNED = "resigned"
    INACTIVE = "inactive"                  # AFK (06.27)
    OTHER_OFFICE = "other_office"          # assumiu outro cargo político (06.24, regra 5)
    DEPOSED = "deposed"                    # 06.25
    CHAMBER_DISSOLVED = "chamber_dissolved"    # Câmara encerrada pela deposição (06.25)


NORMAL_LOSS = frozenset({EndReason.RESIGNED, EndReason.INACTIVE, EndReason.OTHER_OFFICE})      # seguem a sucessão normal (06.24)


class ElectionKind(str, enum.Enum):
    REGULAR = "regular"
    EXTRAORDINARY = "extraordinary"
    RUNOFF = "runoff"                      # só Presidente, entre os empatados (06.8)


class ElectionStatus(str, enum.Enum):
    REGISTRATION = "registration"          # dias 1 a 3
    VOTING = "voting"                      # dias 4 a 7
    CONCLUDED = "concluded"
    NO_CANDIDATES = "no_candidates"        # o titular fica e outra janela abre na hora (06.6)
    CANCELLED = "cancelled"                # a deposição iniciou um mandato novo e completo (06.25)
    TIED = "tied"                          # Presidente: seguiu para nova votação entre os empatados
