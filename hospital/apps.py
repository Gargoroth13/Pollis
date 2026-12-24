from django.apps import AppConfig


class HospitalConfig(AppConfig):
    name = "hospital"

    def ready(self):
        from . import services
        services.register()          # registro das internações (acesso) e ronda alimentar (tick horário)
