from django.apps import AppConfig


class ContasConfig(AppConfig):
    name = 'contas'
    verbose_name = 'Contas'

    def ready(self):
        from . import sinais  # noqa: F401  (liga o que acontece ao sair da conta)
