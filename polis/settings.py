"""
Configurações do projeto Polis.

Nada de segredo (chave secreta, senha de banco etc) fica escrito aqui —
tudo isso vem de variáveis de ambiente, lidas do arquivo .env em
desenvolvimento e definidas direto no painel do host (Railway/Render) em
produção. Veja o .env.example na raiz do projeto.
"""

import os
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")

_INSECURE_DEV_KEY = "django-insecure-troque-isso-antes-de-ir-pra-producao"
SECRET_KEY = os.environ.get("SECRET_KEY", _INSECURE_DEV_KEY)

# DEBUG=True só em desenvolvimento local. Em produção, defina DEBUG=False
# nas variáveis de ambiente do host.
DEBUG = os.environ.get("DEBUG", "True") == "True"

if not DEBUG and SECRET_KEY == _INSECURE_DEV_KEY:
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured("Defina SECRET_KEY no ambiente quando DEBUG=False.")

ALLOWED_HOSTS = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h]


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Apps do jogo
    "accounts",
    "core",  # motor do jogo: tempo, ticks e (futuro) auditoria; o Action Registry vive em players.registry
    "players",  # estado do jogador: energia, QoL, saúde, nutrição, burnout
    "skills",  # Inteligência, Físico e Carisma (design/01) e Especialização (02 §13)
    "geography",  # Estado → Cidade → Bairro → Lote, zoneamento e recursos (design/08)
    "travel",  # localização do jogador e viagem básica (design/04 §20-21)
    "catalog",  # catálogo central de Produtos, Receitas e usos (design/22)
    "ledger",  # registro monetário: contas, lançamentos, reservas, obrigações, remuneração (design/24)
    "inventory",  # inventário pessoal: posse de produtos, consumo, correio (design/05)
    "rankings",  # rankings ao vivo e históricos (design/14)
    "companies",  # empresas: núcleo (fundação, cargo Dono, aporte de capital; design/02)
    "market",  # transparência de mercado: histórico de vendas, agregados, custos da empresa (design/17)
    "schools",  # escolas: matrícula, materiais, qualidade diária (design/03)
    "contracts",  # contratos: fornecimento, empréstimo e o motor dos demais tipos (design/18)
    "properties",  # imóveis: propriedade de lotes, leilões, venda e obra com lote (design/10)
    "bots",  # Bot Test: infraestrutura (design/21; sem modelo neural)
    "history",  # Histórico do Mundo: notícias automáticas, marcos e arquivo permanente (design/12)
    "legislation",  # processo legislativo: propostas, Câmara, sanção, veto, vigor (design/07)
    "budget",  # orçamento público: repasses, plano municipal, pisos, visão fiscal (design/09)
    "politics",  # cargos, eleições, sucessão e salário político (design/06)
    "military",  # Exército, hierarquia, soldo e milícias: pessoal e organização (design/19)
    "web",  # interface do jogador: entrar, navegação e ações (design/SITEMAP)
    "procurement",  # compras públicas: contratos governamentais de fornecimento e estoque institucional (design/09 §17, 18 §18.14, 19 §19.6)
    "works",  # obras públicas: projeto, orçamento reservado, contrato e pagamento (design/09 §14-15, 10 §18-20)
    "hospital",  # internações e alimentação hospitalar de subsistência (design/04, D-20)
    "messaging",      # mensagens privadas, bloqueio e denúncia (R-07)
    "insolvency",  # falência, liquidação e cooldown de empresas (design/25)
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "polis.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "polis.wsgi.application"


# Banco de dados.
# Em desenvolvimento local, sem DATABASE_URL configurada, cai pra sqlite
# (zero configuração pra começar). Em produção, defina DATABASE_URL com a
# string de conexão do Postgres (o Railway/Render já geram isso sozinhos).
DATABASE_URL = os.environ.get("DATABASE_URL")

if DATABASE_URL:
    DATABASES = {"default": dj_database_url.parse(DATABASE_URL, conn_max_age=600)}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }


AUTH_USER_MODEL = "accounts.Usuario"
LOGIN_URL = "web:login"
LOGIN_REDIRECT_URL = "web:index"
LOGOUT_REDIRECT_URL = "web:login"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# --- Motor de tempo (core) ---------------------------------------------
# O tempo do jogo é o tempo real (segundos, dias e meses de calendário), na
# PRÓPRIA time zone do jogo, nunca na do usuário. Só a velocidade é acelerável.
POLIS_GAME_TIMEZONE = os.environ.get("POLIS_GAME_TIMEZONE", TIME_ZONE)

# Segundos REAIS que duram 1 dia de JOGO. 86400 = tempo real (produção).
# Bot Test: 600 (1 dia = 10 min, design/21 §21.3). Só vale ao criar o relógio do
# mundo; depois o valor vive no banco (`manage.py world_clock set-speed`).
POLIS_REAL_SECONDS_PER_GAME_DAY = int(os.environ.get("POLIS_REAL_SECONDS_PER_GAME_DAY", "86400"))

# Versão do jogo registrada em cada execução do Bot Test e em cada decisão (design/21 §21.49, §21.54).
POLIS_GAME_VERSION = "0.1-dev"

# Relatórios de ensaio (JSON) lidos pelo painel econômico da equipe (`bots.panel`). Vazio = painel sem dados.
POLIS_REHEARSALS_DIR = os.environ.get("POLIS_REHEARSALS_DIR", "")
