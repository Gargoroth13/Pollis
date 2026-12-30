"""Mensagens privadas entre jogadores (R-07). Só as duas pessoas leem a conversa; um administrador lê apenas o que foi denunciado (a denúncia guarda a cópia)."""
from django.db import models
from django.db.models import F, Q


class Talk(models.Model):
    """
    A conversa ANÔNIMA de um interessado com o líder da milícia sobre uma Requisição Especial (19 §19.11). Para o outro lado, cada um é só "quem pediu" ou "interessado nº N"; o servidor guarda quem é
    quem para auditoria. O lado do líder é de quem lidera a milícia no momento.
    """

    requisition = models.ForeignKey("military.Requisition", on_delete=models.PROTECT, related_name="talks")
    seller = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")
    number = models.PositiveIntegerField()
    at = models.BigIntegerField()

    class Meta:
        ordering = ["requisition_id", "number"]
        constraints = [models.UniqueConstraint(fields=["requisition", "seller"], name="talk_one_per_seller"), models.UniqueConstraint(fields=["requisition", "number"], name="talk_number")]


class Message(models.Model):
    """Imutável depois de enviada (só `read_at` muda). `contract`: sobre qual contrato se fala, se algum. `talk`: a conversa anônima de uma requisição; estas nunca aparecem junto das outras."""

    sender = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="messages_sent")
    recipient = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="messages_received")
    text = models.TextField()
    contract = models.ForeignKey("contracts.Contract", null=True, blank=True, on_delete=models.PROTECT, related_name="messages")
    talk = models.ForeignKey(Talk, null=True, blank=True, on_delete=models.PROTECT, related_name="messages")
    at = models.BigIntegerField()
    read_at = models.BigIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["recipient", "read_at"], name="message_inbox"), models.Index(fields=["sender", "at"], name="message_sender_at")]
        constraints = [models.CheckConstraint(condition=~Q(sender=F("recipient")), name="message_not_to_self"),
                       models.CheckConstraint(condition=Q(contract__isnull=True) | Q(talk__isnull=True), name="message_one_context")]


class Block(models.Model):
    """`owner` não recebe mais nada de `blocked` (nem lhe escreve enquanto o bloqueio durar)."""

    owner = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="blocks_made")
    blocked = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="blocks_received")
    at = models.BigIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner", "blocked"], name="block_once"), models.CheckConstraint(condition=~Q(owner=F("blocked")), name="block_not_self")]


class Report(models.Model):
    """Denúncia de UMA mensagem recebida. `evidence` copia a mensagem e as anteriores da conversa: é só isto que o administrador lê."""

    OPEN, UPHELD, DISMISSED = "open", "upheld", "dismissed"

    message = models.OneToOneField(Message, on_delete=models.PROTECT, related_name="report")
    reporter = models.ForeignKey("players.Player", on_delete=models.PROTECT, related_name="+")
    reason = models.CharField(max_length=300)
    evidence = models.JSONField()
    status = models.CharField(max_length=10, default=OPEN, choices=[(x, x) for x in (OPEN, UPHELD, DISMISSED)])
    at = models.BigIntegerField()
    decided_at = models.BigIntegerField(null=True, blank=True)
    decided_by = models.ForeignKey("accounts.Usuario", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    note = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["id"]
