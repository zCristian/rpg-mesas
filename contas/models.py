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
