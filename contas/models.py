from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """Usuário do sistema (jogadores, organizadores e equipe das lojas).

    Por enquanto é idêntico ao User padrão do Django. Ele existe desde o
    início porque trocar o modelo de usuário depois da primeira migração é
    muito trabalhoso; assim, dá para acrescentar campos no futuro com uma
    migração comum. Veja:
    https://docs.djangoproject.com/en/6.1/topics/auth/customizing/#using-a-custom-user-model-when-starting-a-project

    Dados de perfil (foto, bio, jogos favoritos) ficam no modelo Perfil.
    Em código, referencie este modelo por `settings.AUTH_USER_MODEL` (em
    ForeignKey) ou `get_user_model()`, nunca importando `contas.models.User`
    direto de outros apps.
    """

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
