from django.db import models
from django.db.models import Q

from .constants import Archetype, BotStatus, Goal, ModelStatus, Personality, RunStatus, Specialization, WakeReason


def _choices(enum_cls):
    return [(m.value, m.value) for m in enum_cls]


class BotRun(models.Model):
    """Uma execução do Bot Test (21 §21.54): identificador, versões, configuração, população-alvo, velocidade, seed global e contadores."""

    name = models.CharField(max_length=80)
    status = models.CharField(max_length=10, choices=_choices(RunStatus), default=RunStatus.RUNNING.value)
    started_game_at = models.BigIntegerField()
    started_real_at = models.DateTimeField()
    ended_game_at = models.BigIntegerField(null=True, blank=True)
    ended_real_at = models.DateTimeField(null=True, blank=True)
    game_version = models.CharField(max_length=60)
    model_version = models.CharField(max_length=60)
    global_seed = models.BigIntegerField()
    target_population = models.PositiveIntegerField()
    creation_interval_real_seconds = models.PositiveIntegerField()
    max_creation_burst = models.PositiveIntegerField()
    clock_real_seconds_per_game_day = models.PositiveIntegerField(null=True, blank=True)       # velocidade do relógio ao iniciar (21 §21.3)
    last_creation_real_at = models.FloatField(null=True, blank=True)                           # segundos reais (Unix) da última criação planejada
    config = models.JSONField(default=dict)
    bots_created = models.PositiveIntegerField(default=0)
    bots_removed = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["id"]
        constraints = [models.CheckConstraint(condition=Q(creation_interval_real_seconds__gt=0), name="botrun_interval_positive")]


class Bot(models.Model):
    """
    Entidade Bot (21 §21.5, §21.60). A CONTA é um jogador normal (`Player`); o Bot só acrescenta a identidade administrativa e o agendamento.
    Personalidade, objetivo e especialização são dimensões independentes; `archetype` apenas registra de qual combinação inicial veio.
    """

    run = models.ForeignKey(BotRun, on_delete=models.PROTECT, related_name="bots")
    player = models.OneToOneField("players.Player", on_delete=models.PROTECT, related_name="bot")
    index = models.PositiveIntegerField()                              # ordem de criação dentro da execução
    seed = models.BigIntegerField()
    archetype = models.CharField(max_length=16, choices=_choices(Archetype))
    personality = models.CharField(max_length=14, choices=_choices(Personality))
    goal = models.CharField(max_length=14, choices=_choices(Goal))
    specialization = models.CharField(max_length=14, choices=_choices(Specialization), default=Specialization.NONE.value)
    status = models.CharField(max_length=8, choices=_choices(BotStatus), default=BotStatus.ACTIVE.value)
    created_game_at = models.BigIntegerField()
    next_eval_at = models.BigIntegerField()
    wake_reason = models.CharField(max_length=20, choices=_choices(WakeReason), default=WakeReason.CREATED.value)
    last_eval_at = models.BigIntegerField(null=True, blank=True)
    eval_count = models.PositiveIntegerField(default=0)
    last_observation = models.JSONField(null=True, blank=True)         # última observação do Bot (a mesma que a política recebeu)
    retired_game_at = models.BigIntegerField(null=True, blank=True)
    memory = models.JSONField(default=dict)                            # memória individual compacta (21 §21.28); ver bots/memory.py

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["status", "next_eval_at", "id"])]
        constraints = [models.UniqueConstraint(fields=["run", "index"], name="bot_unique_index_per_run")]


class BotDecisionLog(models.Model):
    """Log de decisões (21 §21.56): estado observado, ações disponíveis, ação escolhida, score, exploração, modelo, objetivo, reward posterior, resultado."""

    bot = models.ForeignKey(Bot, on_delete=models.CASCADE, related_name="decisions")
    at = models.BigIntegerField()
    eval_no = models.PositiveIntegerField()
    decision_seed = models.BigIntegerField()
    game_version = models.CharField(max_length=60)
    model_version = models.CharField(max_length=60)
    goal = models.CharField(max_length=14)
    observation = models.JSONField()
    available_actions = models.JSONField()          # máscara: {ação: 0|1} (21 §21.21)
    chosen_action = models.CharField(max_length=40, null=True, blank=True)       # None = nenhuma ação (nada disponível ou a política se absteve)
    chosen_target = models.JSONField(null=True, blank=True)
    score = models.FloatField(null=True, blank=True)
    exploration = models.JSONField(default=dict)
    result_code = models.CharField(max_length=60, blank=True, default="")
    reward = models.FloatField(null=True, blank=True)       # preenchido na avaliação seguinte; nunca antes da ação (21 §21.17)
    reward_parts = models.JSONField(null=True, blank=True)       # contribuição de cada componente (CLAUDE.md §6)
    next_observation = models.JSONField(null=True, blank=True)       # preenchido na avaliação seguinte (armazenamento de experiência, 21 §21.26)

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["bot", "eval_no"])]
        constraints = [models.UniqueConstraint(fields=["bot", "eval_no"], name="botdecision_unique_eval")]


class BotActionLog(models.Model):
    """Log de ações (21 §21.55): o suficiente para reconstruir a consequência da ação."""

    bot = models.ForeignKey(Bot, on_delete=models.CASCADE, related_name="actions")
    decision = models.OneToOneField(BotDecisionLog, on_delete=models.CASCADE, related_name="action")
    at = models.BigIntegerField()
    action = models.CharField(max_length=40)
    target = models.JSONField(null=True, blank=True)
    success = models.BooleanField()
    code = models.CharField(max_length=60)
    detail = models.JSONField(default=dict)
    energy_before = models.CharField(max_length=20, blank=True, default="")
    energy_after = models.CharField(max_length=20, blank=True, default="")
    money_before = models.BigIntegerField(null=True, blank=True)
    money_after = models.BigIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["bot", "id"]), models.Index(fields=["action", "success"])]


class BotTickMetric(models.Model):
    """Desempenho do ambiente (21 §21.52, CLAUDE.md §9): tempo de cada passada, decisões e fila de Bots atrasados."""

    run = models.ForeignKey(BotRun, on_delete=models.CASCADE, related_name="metrics")
    game_at = models.BigIntegerField()
    real_seconds = models.FloatField()
    created = models.PositiveIntegerField(default=0)
    evaluated = models.PositiveIntegerField(default=0)
    acted = models.PositiveIntegerField(default=0)
    errors = models.PositiveIntegerField(default=0)
    backlog_after = models.PositiveIntegerField(default=0)       # Bots ainda vencidos depois da passada (fila do scheduler)
    db_queries = models.PositiveIntegerField(default=0)
    db_seconds = models.FloatField(default=0)               # tempo gasto em consultas (CLAUDE.md §9: tempo de banco)
    cpu_seconds = models.FloatField(default=0)              # CPU do processo na passada (tempo de simulação)
    rss_mb = models.FloatField(default=0)                   # pico de memória do processo (RAM); GPU/VRAM entram com o modelo (P1.19)

    class Meta:
        ordering = ["id"]


class PopulationSnapshot(models.Model):
    """Foto da população por dia de jogo (population_daily.csv de 21 §21.53)."""

    run = models.ForeignKey(BotRun, on_delete=models.CASCADE, related_name="snapshots")
    game_day = models.IntegerField()
    taken_at = models.BigIntegerField()
    total_active = models.PositiveIntegerField()
    data = models.JSONField()        # contagens por status, arquétipo, personalidade, objetivo e especialização

    class Meta:
        ordering = ["run_id", "game_day"]
        constraints = [models.UniqueConstraint(fields=["run", "game_day"], name="populationsnapshot_one_per_day")]


class ModelVersion(models.Model):
    """Checkpoint do modelo compartilhado (21 §21.30): identificador único, nunca sobrescrito. Só um fica ATIVO; os antigos continuam disponíveis para rollback e replay."""

    number = models.PositiveIntegerField(unique=True)                  # NN-001, NN-002...
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    run = models.ForeignKey(BotRun, null=True, blank=True, on_delete=models.PROTECT, related_name="model_versions")
    status = models.CharField(max_length=12, choices=_choices(ModelStatus), default=ModelStatus.EXPERIMENTAL.value)
    weights = models.JSONField()
    hyperparameters = models.JSONField(default=dict)
    training = models.JSONField(default=dict)                          # amostras, perdas, tempo (training_metrics.csv)
    evaluation = models.JSONField(null=True, blank=True)               # por arquétipo e por sistema, contra o pai (21 §21.32)
    first_decision_id = models.BigIntegerField(null=True, blank=True)
    last_decision_id = models.BigIntegerField(null=True, blank=True)
    created_real_at = models.DateTimeField()
    created_game_at = models.BigIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["status"], condition=models.Q(status="active"), name="bots_one_active_model")]

    @property
    def key(self) -> str:
        return f"NN-{self.number:03d}"


class EconomyDay(models.Model):
    """Foto econômica diária da execução (economy_daily.csv, 21 §21.43, §21.53). Só agregados; ferramenta de Admin, invisível ao Bot."""

    run = models.ForeignKey(BotRun, on_delete=models.CASCADE, related_name="economy_days")
    game_day = models.IntegerField()
    taken_at = models.BigIntegerField()
    data = models.JSONField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["run", "game_day"], name="bots_economy_one_per_day")]


class Anomaly(models.Model):
    """Sinal de investigação (21 §21.50), não conclusão. Um por (execução, código, assunto, dia de jogo)."""

    run = models.ForeignKey(BotRun, on_delete=models.CASCADE, related_name="anomalies")
    code = models.CharField(max_length=30)
    subject = models.CharField(max_length=80)
    game_day = models.IntegerField()
    at = models.BigIntegerField()
    detail = models.JSONField(default=dict)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["run", "code", "subject", "game_day"], name="bots_anomaly_once_a_day")]
        indexes = [models.Index(fields=["run", "-at"], name="bots_anomaly_recent")]


class CitizenHistory(models.Model):
    """O que o cenário deu a quem já vivia no país antes do dia zero (P-16): registro único e imutável, para que toda idade, skill, diploma e mandato de partida tenha origem."""

    bot = models.OneToOneField(Bot, on_delete=models.PROTECT, related_name="history")
    scenario = models.CharField(max_length=80)
    account_days = models.PositiveIntegerField()
    skills = models.JSONField()                                             # {skill: pontos} somados ao nível inicial
    course = models.CharField(max_length=24, null=True, blank=True)
    served = models.JSONField(default=dict)                                 # {cargo: mandatos}
    at = models.BigIntegerField()

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("a história de um cidadão não muda")
        super().save(*args, **kwargs)
