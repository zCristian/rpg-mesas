from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils.functional import cached_property


class User(AbstractUser):
    """Usuário do sistema (jogadores, organizadores e equipe das lojas).

    É o User padrão do Django mais o celular para avisos. Ele existe desde o
    início porque trocar o modelo de usuário depois da primeira migração é
    muito trabalhoso; assim, dá para acrescentar campos no futuro com uma
    migração comum. Veja:
    https://docs.djangoproject.com/en/6.1/topics/auth/customizing/#using-a-custom-user-model-when-starting-a-project

    Perfil mínimo (decisão de 2026-12-22): nome e sobrenome ficam aqui, e a
    foto vem da conta Google. Jogos favoritos esperam até terem uso. Em código, referencie este modelo por `settings.AUTH_USER_MODEL` (em
    ForeignKey) ou `get_user_model()`, nunca importando `contas.models.User`
    direto de outros apps.
    """

    # Para a loja avisar pelo WhatsApp que a mesa caiu. Obrigatório só para criar mesa; só números, com o 55 (celular.py).
    celular = models.CharField(max_length=15, blank=True, default='', db_default='')
    # Já respondeu à pergunta do celular, com o número ou com "Agora não": o site não insiste.
    celular_respondido = models.BooleanField('respondeu sobre o celular', default=False, db_default=False)

    # Partes de sobrenome que não viram inicial: "Ana da Silva" → "Ana S."
    PARTICULAS = frozenset({'da', 'das', 'de', 'do', 'dos', 'e'})

    @property
    def nome_publico(self):
        """Como a pessoa aparece nas páginas públicas: "Bruno A.".

        Primeiro nome e a inicial do sobrenome (decisão de 2026-12-22): as
        páginas da loja e da mesa são abertas, sem login, então não mostram o
        nome completo (LGPD). Sem nome cadastrado, usa o nome de usuário.
        """
        partes = self.first_name.split()
        if not partes:
            return self.username
        sobrenomes = [s for s in self.last_name.split() if s.lower() not in self.PARTICULAS]
        if not sobrenomes:
            return partes[0]
        return f'{partes[0]} {sobrenomes[0][0].upper()}.'

    @cached_property
    def foto(self):
        """URL da foto da conta Google, ou '' (quem entrou por e-mail não tem)."""
        conta = self.socialaccount_set.filter(provider='google').first()
        return conta.extra_data.get('picture', '') if conta else ''

    @property
    def inicial(self):
        """Letra do círculo que substitui a foto."""
        return (self.first_name or self.username or '?')[0].upper()


class Aparelho(models.Model):
    """Um navegador em que a pessoa ativou os avisos (contas/avisos.py). Some ao desativar ou ao sair da conta."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='aparelhos')
    endereco = models.CharField('endereço no serviço de notificações', max_length=1000, unique=True)
    p256dh = models.CharField(max_length=120)  # a chave que cifra o aviso para este aparelho
    auth = models.CharField(max_length=40)
    visto_em = models.DateTimeField('visto em')

    def __str__(self):
        return f'Aparelho de {self.usuario}'
