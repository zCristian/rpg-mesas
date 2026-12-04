"""Cria o usuário administrador a partir de variáveis de ambiente, se faltar.

Roda a cada início do servidor (bin/iniciar.sh), para o primeiro deploy já
ter acesso ao admin sem precisar de um terminal na hospedagem. Usa as mesmas
variáveis do `createsuperuser --noinput` do Django:

    DJANGO_SUPERUSER_USERNAME, DJANGO_SUPERUSER_PASSWORD, DJANGO_SUPERUSER_EMAIL

- Sem usuário ou senha definidos: não faz nada.
- Usuário já existe: não faz nada (nunca troca a senha; troque pelo admin).
- Senha fraca: falha, porque o admin fica exposto na internet.

Depois do primeiro deploy, apague DJANGO_SUPERUSER_PASSWORD da hospedagem:
o admin já existe, e a senha não precisa ficar guardada lá.
"""

import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Cria o superusuário a partir de DJANGO_SUPERUSER_* se ele ainda não existir.'

    def handle(self, *args, **options):
        username = os.environ.get('DJANGO_SUPERUSER_USERNAME')
        senha = os.environ.get('DJANGO_SUPERUSER_PASSWORD')
        email = os.environ.get('DJANGO_SUPERUSER_EMAIL', '')

        if not username or not senha:
            self.stdout.write('Sem DJANGO_SUPERUSER_USERNAME/PASSWORD; nenhum admin criado.')
            return

        User = get_user_model()
        if User.objects.filter(username=username).exists():
            self.stdout.write(f'Admin "{username}" já existe; nada a fazer.')
            return

        try:
            validate_password(senha, User(username=username, email=email))
        except ValidationError as erro:
            raise CommandError('Senha do admin recusada: ' + ' '.join(erro.messages))

        User.objects.create_superuser(username=username, email=email, password=senha)
        self.stdout.write(self.style.SUCCESS(f'Admin "{username}" criado.'))
