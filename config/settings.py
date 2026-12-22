"""
Configurações do projeto RPG Mesas.

Tudo que muda entre o computador local e a produção (chave secreta, DEBUG,
banco de dados, domínios) vem de variáveis de ambiente. Localmente elas são
lidas do arquivo `.env` (copie `.env.example`); em produção, a hospedagem
define as variáveis direto, sem arquivo.

Referências:
https://docs.djangoproject.com/en/6.1/topics/settings/
https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/
"""

import os
from pathlib import Path

import dj_database_url
from django.contrib.messages import constants as mensagens
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# Carrega o .env (se existir) para dentro de os.environ.
# Variáveis já definidas no ambiente têm prioridade sobre o arquivo.
load_dotenv(BASE_DIR / '.env')


def env_obrigatoria(nome):
    """Lê uma variável que precisa existir; falha cedo com uma mensagem clara."""
    valor = os.environ.get(nome)
    if not valor:
        raise ImproperlyConfigured(
            f'A variável de ambiente {nome} não está definida. '
            'Localmente, copie .env.example para .env e preencha.'
        )
    return valor


def env_bool(nome, padrao=False):
    """Interpreta 'true', '1', 'sim'... como True. Ausente → padrao."""
    valor = os.environ.get(nome)
    if valor is None:
        return padrao
    return valor.strip().lower() in {'1', 'true', 'yes', 'sim', 'on'}


def env_lista(nome):
    """Lê uma lista separada por vírgulas: 'a.com, b.com' → ['a.com', 'b.com']."""
    return [item.strip() for item in os.environ.get(nome, '').split(',') if item.strip()]


# Segurança
# https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/

SECRET_KEY = env_obrigatoria('SECRET_KEY')

# Desligado por padrão: esquecer a variável em produção não expõe nada.
DEBUG = env_bool('DEBUG')

# Com DEBUG=True e lista vazia, o Django já aceita localhost/127.0.0.1.
ALLOWED_HOSTS = env_lista('ALLOWED_HOSTS')

# Origens HTTPS confiáveis para formulários (ex.: https://rpgmesas.com.br).
CSRF_TRUSTED_ORIGINS = env_lista('CSRF_TRUSTED_ORIGINS')

# No Railway, o domínio gerado (ex.: rpg-mesas.up.railway.app) chega nesta
# variável; aceitá-lo aqui evita configurar o mesmo domínio duas vezes.
# Um domínio próprio continua indo em ALLOWED_HOSTS/CSRF_TRUSTED_ORIGINS.
if dominio_railway := os.environ.get('RAILWAY_PUBLIC_DOMAIN'):
    ALLOWED_HOSTS.append(dominio_railway)
    CSRF_TRUSTED_ORIGINS.append(f'https://{dominio_railway}')

if not DEBUG:
    # O Railway recebe o HTTPS no proxy dele e repassa a requisição ao Django
    # por HTTP, com o cabeçalho X-Forwarded-Proto (sempre "https", segundo a
    # documentação). Sem esta linha, o Django acharia que é HTTP e o
    # SECURE_SSL_REDIRECT redirecionaria para sempre.
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = env_bool('SECURE_SSL_REDIRECT', True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'contas',
    'mesas',
]

# Modelo de usuário próprio (ver contas/models.py).
AUTH_USER_MODEL = 'contas.User'

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # Serve os arquivos estáticos em produção (logo depois do SecurityMiddleware).
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        # templates/ do projeto: base.html e páginas compartilhadas (e, no M3,
        # as telas do allauth sobrescritas). Páginas de cada app ficam em
        # <app>/templates/<app>/, encontradas via APP_DIRS.
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Database
# https://docs.djangoproject.com/en/6.1/ref/settings/#databases
# Sem DATABASE_URL, usa o SQLite local. Em produção:
# DATABASE_URL=postgres://usuario:senha@host:5432/banco

DATABASES = {
    'default': dj_database_url.config(
        default=f'sqlite:///{BASE_DIR / "db.sqlite3"}',
        conn_max_age=600,
        conn_health_checks=True,
    ),
}


# Password validation
# https://docs.djangoproject.com/en/6.1/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/6.1/topics/i18n/

LANGUAGE_CODE = 'pt-br'

TIME_ZONE = 'America/Sao_Paulo'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.1/howto/static-files/
# https://whitenoise.readthedocs.io/

STATIC_URL = 'static/'

# static/ do projeto: CSS e imagens do site todo (o base.html usa).
# Arquivos de um app só ficam em <app>/static/<app>/.
STATICFILES_DIRS = [BASE_DIR / 'static']

# Para onde o `collectstatic` copia os arquivos no deploy (fora do git).
STATIC_ROOT = BASE_DIR / 'staticfiles'

STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        # Em produção: arquivos comprimidos e com hash no nome (cache longo).
        # Esse modo exige rodar `collectstatic` antes; por isso fica só
        # para DEBUG=False, e o desenvolvimento e os testes usam o padrão.
        'BACKEND': (
            'django.contrib.staticfiles.storage.StaticFilesStorage'
            if DEBUG
            else 'whitenoise.storage.CompressedManifestStaticFilesStorage'
        ),
    },
}

# O padrão do whitenoise segue o DEBUG *em tempo de execução*, e o executor de
# testes força DEBUG=False; aí ele procura staticfiles/ (que só existe após o
# collectstatic) e avisa a cada teste. Fixando no DEBUG do ambiente, testes
# locais se comportam como o desenvolvimento, e em produção o aviso continua.
WHITENOISE_AUTOREFRESH = DEBUG


# Email
# https://docs.djangoproject.com/en/6.1/topics/email/#topic-email-configuration

MAILERS = {
    'default': {
        'BACKEND': 'django.core.mail.backends.console.EmailBackend',
    },
}


# Mensagens ("Você entrou na mesa!", erros)
# https://docs.djangoproject.com/en/6.1/ref/contrib/messages/
# O nível de erro do Django se chama "error"; no Bootstrap, a cor é "danger".
MESSAGE_TAGS = {mensagens.ERROR: 'danger'}
