"""Números da comunicação entre jogadores (R-07, mandato do GD de 2026-12-30). Todos [PROV]; tempo em segundos de JOGO."""
from companies.params import ProvisionalRow

MAX_TEXT = 1_000                         # caracteres por mensagem
MAX_REASON = 300
HOUR_SECONDS, MAX_PER_HOUR = 3_600, 30   # quantas uma pessoa envia por hora, somando todos os destinatários
MAX_UNANSWERED = 5                       # seguidas para a mesma pessoa sem ela responder; a resposta zera
MAX_NEW_PEOPLE_PER_DAY = 20              # com quantas pessoas que nunca conversaram com ela uma pessoa puxa conversa por dia
CONTEXT_BEFORE_REPORT = 10               # mensagens anteriores que o administrador vê junto com a denunciada

SOURCE = "R-07, mandato do GD de 2026-12-30"


def provisional_table():
    rows = (("max_text", MAX_TEXT, "caracteres por mensagem"), ("max_per_hour", MAX_PER_HOUR, "mensagens por hora de jogo, por remetente"), ("max_unanswered", MAX_UNANSWERED, "seguidas sem resposta para a mesma pessoa"),
            ("max_new_people_per_day", MAX_NEW_PEOPLE_PER_DAY, "conversas novas por dia de jogo"), ("context_before_report", CONTEXT_BEFORE_REPORT, "mensagens anteriores que a denúncia leva junto"))
    return [ProvisionalRow("messaging", k, str(v), why, SOURCE) for k, v, why in rows]
