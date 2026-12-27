from django.apps import AppConfig


class HospitalConfig(AppConfig):
    name = "hospital"

    def ready(self):
        from . import registration, services
        registration.register()
        services.register()          # registro das internações (acesso) e ronda alimentar (tick horário)
