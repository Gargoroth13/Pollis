from django.apps import AppConfig


class BudgetConfig(AppConfig):
    name = "budget"

    def ready(self):
        from . import bonds, registration

        registration.register()      # ações no Action Registry
        bonds.register()             # vencimento dos títulos e quitação das obrigações dos governos no tick diário
