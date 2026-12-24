"""Obras públicas (design/09 §14-15; 10 §18-20)."""
import enum


class WorkStatus(str, enum.Enum):
    OPEN = "open"                  # publicada, com o orçamento reservado: qualquer Construtora apta pode assumir
    BUILDING = "building"          # contratada e em obra
    COMPLETED = "completed"        # paga; o prédio é público
    CANCELLED = "cancelled"        # o governo desistiu antes de contratar, ou depois do prazo vencido
    FAILED = "failed"              # a Construtora faliu
