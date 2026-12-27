from django.apps import AppConfig


class SchoolsConfig(AppConfig):
    name = "schools"

    def ready(self):
        from . import expansion, learning, private, quality, registration, services, staff, university

        services.register()          # matrícula inicial no bairro (hook de criação do jogador)
        quality.register()           # ciclo diário de qualidade: retrato dos materiais, decaimento, qualidade do dia
        staff.register()             # salário e bônus do Trabalhar na escola; guardas de contratação
        university.register()        # diplomas, skills do curso e entrega diária
        private.register()           # escola particular: fundação, mensalidade, professores, fechamento
        expansion.register()         # estrela por obra
        learning.register()          # fase escolar e efeito da qualidade em Estudar
        registration.register()      # trocar de escola no Action Registry
