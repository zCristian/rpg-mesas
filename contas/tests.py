"""Testes de contas: garantir_admin, nome público, login sem senha (allauth) e perfil."""

import os
import re
import subprocess
import sys
from unittest import skipUnless
from io import StringIO
from unittest import mock

from allauth.socialaccount.models import SocialAccount
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from mesas.models import TRAVA_SAIDA

VARIAVEIS = {
    'DJANGO_SUPERUSER_USERNAME': 'dono',
    'DJANGO_SUPERUSER_PASSWORD': 'mesa-de-rpg-quinta-19h',
    'DJANGO_SUPERUSER_EMAIL': 'dono@example.com',
}


def rodar(variaveis):
    # clear=True: o teste não depende das variáveis da máquina de quem roda.
    with mock.patch.dict(os.environ, variaveis, clear=True):
        call_command('garantir_admin', stdout=StringIO())


class GarantirAdminTests(TestCase):
    def test_cria_o_admin_pelas_variaveis(self):
        rodar(VARIAVEIS)
        admin = get_user_model().objects.get(username='dono')
        self.assertTrue(admin.is_superuser and admin.is_staff)
        self.assertTrue(admin.check_password('mesa-de-rpg-quinta-19h'))
        self.assertEqual(admin.email, 'dono@example.com')

    def test_sem_variaveis_nao_faz_nada(self):
        rodar({})
        self.assertFalse(get_user_model().objects.exists())

    def test_admin_existente_nao_tem_a_senha_trocada(self):
        get_user_model().objects.create_superuser('dono', 'dono@example.com', 'senha-trocada-no-admin')
        rodar(VARIAVEIS)
        self.assertTrue(get_user_model().objects.get(username='dono').check_password('senha-trocada-no-admin'))

    def test_senha_fraca_e_recusada(self):
        with self.assertRaisesMessage(CommandError, 'Senha do admin recusada'):
            rodar({**VARIAVEIS, 'DJANGO_SUPERUSER_PASSWORD': '12345678'})
        self.assertFalse(get_user_model().objects.exists())


class NomePublicoTests(SimpleTestCase):
    """Nas páginas públicas: primeiro nome + inicial do sobrenome (LGPD)."""

    def nome(self, first_name='', last_name='', username='usuario'):
        return get_user_model()(username=username, first_name=first_name, last_name=last_name).nome_publico

    def test_primeiro_nome_e_inicial(self):
        self.assertEqual(self.nome('Bruno', 'Almeida'), 'Bruno A.')
        self.assertEqual(self.nome('Bruno', 'almeida'), 'Bruno A.')

    def test_nome_composto_e_particula(self):
        self.assertEqual(self.nome('Ana Paula', 'da Silva'), 'Ana S.')
        self.assertEqual(self.nome('João', 'dos Santos e Souza'), 'João S.')

    def test_sem_sobrenome_ou_sem_nome(self):
        self.assertEqual(self.nome('Bruno'), 'Bruno')
        self.assertEqual(self.nome(username='dono'), 'dono')


def codigo_do_ultimo_email():
    return re.search(r'\b(\d{6})\b', mail.outbox[-1].body).group(1)


@skipUnless(settings.LOGIN_POR_EMAIL, 'login por e-mail desligado (LOGIN_POR_EMAIL)')
class LoginPorEmailTests(TestCase):
    """Sem senha: o e-mail recebe um código de 6 dígitos (decisões de 2026-12-22)."""

    def test_cadastro_sem_senha_confirma_o_email_e_volta_para_a_mesa(self):
        resposta = self.client.post(reverse('account_signup'), {
            'first_name': 'Ana', 'last_name': 'Souza', 'email': 'ana@example.org', 'next': '/m/12/',
        })
        self.assertRedirects(resposta, reverse('account_email_verification_sent'), fetch_redirect_response=False)
        resposta = self.client.post(resposta['Location'], {'code': codigo_do_ultimo_email()})
        self.assertRedirects(resposta, '/m/12/', fetch_redirect_response=False)

        ana = get_user_model().objects.get(email='ana@example.org')
        self.assertEqual((ana.first_name, ana.last_name, ana.nome_publico), ('Ana', 'Souza', 'Ana S.'))
        self.assertFalse(ana.has_usable_password())
        self.assertEqual(int(self.client.session['_auth_user_id']), ana.pk)

    def test_entrar_com_codigo(self):
        get_user_model().objects.create(username='beto', email='beto@example.org', first_name='Beto')
        resposta = self.client.post(reverse('account_request_login_code'), {'email': 'beto@example.org', 'next': '/m/12/'})
        codigo = codigo_do_ultimo_email()
        self.assertRegex(codigo, r'^\d{6}$')
        resposta = self.client.post(resposta['Location'], {'code': codigo})
        self.assertRedirects(resposta, '/m/12/', fetch_redirect_response=False)

    def test_codigo_errado_nao_entra(self):
        get_user_model().objects.create(username='beto', email='beto@example.org')
        resposta = self.client.post(reverse('account_request_login_code'), {'email': 'beto@example.org'})
        certo = codigo_do_ultimo_email()
        self.client.post(resposta['Location'], {'code': '000000' if certo != '000000' else '111111'})
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_tela_de_entrar_tem_o_codigo_por_email_e_guarda_o_next(self):
        resposta = self.client.get(reverse('account_login') + '?next=/m/12/')
        self.assertContains(resposta, 'Receber o código por e-mail')
        self.assertContains(resposta, 'name="next" value="/m/12/"')
        self.assertContains(resposta, reverse('account_signup') + '?next=/m/12/')


# Roda num processo à parte: as configurações e as rotas do allauth são montadas
# quando o Django carrega, então não dá para trocar o modo dentro do teste.
SO_GOOGLE = """
from django.conf import settings
from django.core.management import call_command
from django.test import Client
call_command('migrate', verbosity=0)  # banco em memória (DATABASE_URL), longe do db.sqlite3
settings.ALLOWED_HOSTS.append('testserver')
c = Client()
tela = c.get('/contas/login/?next=/m/12/').content.decode()
print('google' if 'Continuar com o Google' in tela else 'sem google')
print('codigo' if 'Receber o código' in tela else 'sem codigo')
print('cadastro', c.get('/contas/signup/').status_code)
print('pedir codigo', c.get('/contas/login/code/').status_code)
r = c.post('/contas/google/login/?next=/m/12/')
print('vai ao google' if r['Location'].startswith('https://accounts.google.com/') else r['Location'])
"""


class ModoSoGoogleTests(SimpleTestCase):
    """Produção, sem domínio próprio para o e-mail: só o Google (LOGIN_POR_EMAIL=False)."""

    def test_so_google_sem_cadastro_nem_codigo_por_email(self):
        env = {**os.environ, 'DEBUG': 'True', 'LOGIN_POR_EMAIL': 'False', 'DATABASE_URL': 'sqlite://:memory:',
               'GOOGLE_CLIENT_ID': 'teste.apps.googleusercontent.com', 'GOOGLE_CLIENT_SECRET': 'segredo-de-teste'}
        manage = settings.BASE_DIR / 'manage.py'
        check = subprocess.run([sys.executable, manage, 'check'], env=env, capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stderr)
        saida = subprocess.run([sys.executable, manage, 'shell', '-v', '0', '-c', SO_GOOGLE],
                               env=env, capture_output=True, text=True)
        self.assertEqual(saida.stdout.split('\n')[:5],
                         ['google', 'sem codigo', 'cadastro 404', 'pedir codigo 404', 'vai ao google'], saida.stderr)


class TelaDeEntrarTests(TestCase):
    @override_settings(LOGIN_COM_GOOGLE=False, LOGIN_POR_EMAIL=False)
    def test_sem_nenhum_login_configurado_avisa(self):
        resposta = self.client.get(reverse('account_login'))
        self.assertContains(resposta, 'O login ainda não está configurado')
        self.assertNotContains(resposta, 'Continuar com o Google')

    def test_admin_continua_entrando_com_usuario_e_senha(self):
        get_user_model().objects.create_superuser('dono', 'dono@example.com', 'mesa-de-rpg-quinta-19h')
        self.assertTrue(self.client.login(username='dono', password='mesa-de-rpg-quinta-19h'))

    def test_topo_mostra_entrar_com_volta_para_a_pagina(self):
        resposta = self.client.get(reverse('mesas:home'))
        self.assertContains(resposta, reverse('account_login') + '?next=/')


class PerfilTests(TestCase):
    def setUp(self):
        self.ana = get_user_model().objects.create(username='ana', first_name='Ana', last_name='Souza', email='ana@example.org')
        self.client.force_login(self.ana)

    def test_pede_login(self):
        self.client.logout()
        resposta = self.client.get(reverse('contas:perfil'))
        self.assertRedirects(resposta, reverse('account_login') + '?next=/perfil/', fetch_redirect_response=False)

    def test_troca_o_nome(self):
        resposta = self.client.post(reverse('contas:perfil'), {'first_name': 'Ana Clara', 'last_name': 'Souza'}, follow=True)
        self.assertContains(resposta, 'Perfil atualizado.')
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.nome_publico, 'Ana S.')
        self.assertEqual(self.ana.first_name, 'Ana Clara')

    def test_nome_improprio_e_recusado(self):
        for campo in ('first_name', 'last_name'):
            with self.subTest(campo):
                dados = {'first_name': 'Ana', 'last_name': 'Souza', campo: 'Merda'}
                resposta = self.client.post(reverse('contas:perfil'), dados)
                self.assertFormError(resposta.context['form'], campo, 'Palavras impróprias são proibidas.')

    def salvar_celular(self, celular):
        resposta = self.client.post(reverse('contas:perfil'), {'first_name': 'Ana', 'last_name': 'Souza', 'celular': celular})
        self.ana.refresh_from_db()
        return resposta

    def test_celular_de_varias_formas_vira_um_numero_so(self):
        for escrito, guardado in {
            '(47) 99999-8888': '5547999998888', '47999998888': '5547999998888', '047 99999 8888': '5547999998888',
            '+55 47 99999-8888': '5547999998888', '5547999998888': '5547999998888',
            '+351 912 345 678': '351912345678', '': '',
        }.items():
            with self.subTest(escrito):
                self.salvar_celular(escrito)
                self.assertEqual(self.ana.celular, guardado)

    def test_celular_que_nao_da_para_avisar_e_recusado(self):
        for escrito in ('99999-8888', '(47) 3333-4444', '(00) 99999-8888', 'abc', '+12'):
            with self.subTest(escrito):
                self.assertTrue(self.salvar_celular(escrito).context['form'].has_error('celular'))
                self.assertEqual(self.ana.celular, '')

    def test_o_perfil_mostra_o_celular_e_apagar_tira(self):
        self.salvar_celular('47999998888')
        self.assertContains(self.client.get(reverse('contas:perfil')), 'value="(47) 99999-8888"')
        self.salvar_celular('')
        self.assertEqual((self.ana.celular, self.ana.celular_respondido), ('', True))

    def test_quem_organiza_uma_mesa_marcada_nao_tira_o_celular(self):
        self.salvar_celular('47999998888')
        with mock.patch('contas.forms.mesas_marcadas') as marcadas:
            marcadas.return_value.exists.return_value = True
            self.assertFormError(self.salvar_celular('').context['form'], 'celular',
                                 'Você organiza uma mesa marcada. Dá para tirar o celular depois que ela acabar.')
            self.salvar_celular('47911112222')  # trocar, pode
        self.assertEqual(self.ana.celular, '5547911112222')

    def test_nome_e_obrigatorio(self):
        resposta = self.client.post(reverse('contas:perfil'), {'first_name': '', 'last_name': 'Souza'})
        self.assertContains(resposta, 'is-invalid')

    def test_topo_mostra_a_inicial_sem_foto_e_a_foto_do_google(self):
        self.assertContains(self.client.get(reverse('mesas:home')), '<span class="avatar avatar-inicial" aria-hidden="true">A</span>', html=True)
        SocialAccount.objects.create(user=self.ana, provider='google', uid='1', extra_data={'picture': 'https://lh3.googleusercontent.com/a/ana'})
        self.assertContains(self.client.get(reverse('mesas:home')), 'src="https://lh3.googleusercontent.com/a/ana"')


class TermosTests(TestCase):
    """Termos de uso (decisões de 2026-12-23: 18 anos, cobrança do mestre na descrição)."""

    def test_pagina_aberta_e_linkada_no_rodape(self):
        resposta = self.client.get(reverse('contas:termos'))
        self.assertContains(resposta, 'Termos de uso')
        self.assertContains(resposta, '18 anos ou mais')
        self.assertContains(resposta, 'Se você cobra algo além do valor da loja, escreva na descrição.')
        self.assertContains(resposta, 'A equipe da loja também pode cancelar uma mesa, até o início ou, se ninguém fez check-in, depois dele.')
        self.assertContains(self.client.get(reverse('mesas:home')), 'href="/termos/">Termos</a>')

    def test_a_trava_de_saida_e_a_do_site(self):
        """O prazo escrito nos termos é o que o site cumpre: se a regra mudar, o texto muda junto."""
        minutos = int(TRAVA_SAIDA.total_seconds() // 60)
        self.assertContains(self.client.get(reverse('contas:termos')), f'até {minutos} minutos antes do início')

    def test_quem_entra_confirma_a_idade_e_aceita_os_termos(self):
        for tela in ('account_login', 'account_signup'):
            with self.subTest(tela=tela):
                resposta = self.client.get(reverse(tela))
                self.assertContains(resposta, 'você confirma que tem 18 anos ou mais')
                self.assertContains(resposta, 'href="/termos/">termos de uso</a>')

    @override_settings(NOME_DO_RESPONSAVEL='Ana Souza', EMAIL_DE_CONTATO='contato@example.org')
    def test_com_responsavel_e_email(self):
        for pagina in ('contas:termos', 'contas:privacidade'):
            with self.subTest(pagina=pagina):
                resposta = self.client.get(reverse(pagina))
                self.assertContains(resposta, 'Ana Souza')
                self.assertContains(resposta, 'mailto:contato@example.org')

    @override_settings(NOME_DO_RESPONSAVEL='', EMAIL_DE_CONTATO='')
    def test_sem_responsavel_nem_email_nao_quebra(self):
        for pagina in ('contas:termos', 'contas:privacidade'):
            with self.subTest(pagina=pagina):
                resposta = self.client.get(reverse(pagina))
                self.assertContains(resposta, 'fale com quem administra o site')
                self.assertNotContains(resposta, 'Quem mantém o site')


class PrivacidadeTests(TestCase):
    """O Google exige o link da política para publicar o login (decisão de 2026-12-22)."""

    def test_pagina_aberta_e_linkada_no_rodape_e_no_login(self):
        resposta = self.client.get(reverse('contas:privacidade'))
        self.assertContains(resposta, 'Política de privacidade')
        self.assertContains(resposta, '"Ana S."')
        self.assertContains(self.client.get(reverse('mesas:home')), 'href="/privacidade/">Privacidade</a>')
        self.assertContains(self.client.get(reverse('account_login')), 'href="/privacidade/">política de privacidade</a>')

    @override_settings(EMAIL_DE_CONTATO='contato@example.org')
    def test_mostra_o_email_de_contato_da_variavel(self):
        self.assertContains(self.client.get(reverse('contas:privacidade')), 'mailto:contato@example.org')

    @override_settings(EMAIL_DE_CONTATO='')
    def test_sem_email_de_contato_nao_quebra(self):
        self.assertContains(self.client.get(reverse('contas:privacidade')), 'fale com quem administra o site')

    def test_conta_o_checkin_e_o_que_a_loja_ve(self):
        resposta = self.client.get(reverse('contas:privacidade'))
        self.assertContains(resposta, 'Check-in:')
        self.assertContains(resposta, 'O painel nunca diz quem faltou.')

    def test_conta_o_que_o_painel_da_loja_mostra_das_pessoas(self):
        """M5: o painel mostra os clientes mais frequentes e o público de cada organizador."""
        resposta = self.client.get(reverse('contas:privacidade'))
        self.assertContains(resposta, 'quantas pessoas cada organizador trouxe')
        self.assertContains(resposta, 'os clientes que mais vieram jogar, pelo nome público e o número de dias')
