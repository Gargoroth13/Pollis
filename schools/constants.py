"""Vocabulário das Escolas (design/03)."""
import enum

MATERIALS_PRODUCT = "school_supplies"      # Materiais escolares (22): o que determina a Qualidade Base (03 §8)
MAX_MATERIALS_PER_MOVEMENT = 10 ** 9
MAX_NAME = 80
MIN_STARS, MAX_STARS = 1, 5


class SchoolKind(str, enum.Enum):
    PUBLIC = "public"          # orçamento do governo (03 §5)
    PRIVATE = "private"        # controlada por um jogador (03 §6)


class MaterialOperation(str, enum.Enum):
    PURCHASE = "purchase"      # entra: compra de materiais (P1.05b liga o pagamento)
    DECAY = "decay"            # sai: decaimento diário (03 §9)


class EnrollmentEnd(str, enum.Enum):
    TRANSFER = "transfer"      # trocou de escola no mesmo bairro (03 §2)
    COMPLETED = "completed"    # a fase escolar terminou (03 §16; mandato de 2026-12-27, 4.10)
    EXPELLED = "expelled"      # não pagou a mensalidade: foi para uma pública (03 §6.1; 4.3)
    CLOSED = "closed"          # a escola particular fechou: foi para uma pública (4.3)


class StaffKind(str, enum.Enum):
    DIRECTOR = "director"      # nomeado pelo Prefeito, que define o salário dele (03 §5.1; 06)
    TEACHER = "teacher"        # contratado pelo Diretor (03 §10)


class StaffStatus(str, enum.Enum):
    OPEN = "open"
    FILLED = "filled"
    CLOSED = "closed"
