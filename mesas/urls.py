from datetime import date

from django.urls import path, register_converter

from . import views, views_da_loja, views_do_acervo


class Data:
    """Uma data no endereço: /dias/2027-01-15/. A que não existe (31/02) dá página não encontrada."""

    regex = r'\d{4}-\d{2}-\d{2}'

    def to_python(self, valor):
        return date.fromisoformat(valor)  # ValueError: o Django entende como "não é este endereço"

    def to_url(self, valor):
        return valor.isoformat()


register_converter(Data, 'data')

# Namespace: nos templates, use {% url 'mesas:home' %}.
app_name = 'mesas'

urlpatterns = [
    path('', views.home, name='home'),
    path('l/<slug:slug>/', views.loja, name='loja'),
    path('l/<slug:slug>/painel/', views.painel, name='painel'),
    path('l/<slug:slug>/painel/analise/', views.analise, name='analise'),
    # A área da loja, só para a equipe.
    path('l/<slug:slug>/dias/', views_da_loja.dias, name='dias'),
    path('l/<slug:slug>/dias/<data:data>/', views_da_loja.dia, name='dia'),
    path('l/<slug:slug>/fechar/', views_da_loja.fechar, name='fechar'),
    path('l/<slug:slug>/eventos/', views_da_loja.eventos, name='eventos'),
    path('l/<slug:slug>/eventos/novo/', views_da_loja.marcar_evento, name='marcar_evento'),
    path('l/<slug:slug>/eventos/<int:pk>/tirar/', views_da_loja.tirar_evento, name='tirar_evento'),
    path('l/<slug:slug>/avisar/', views_da_loja.avisar, name='avisar'),
    path('l/<slug:slug>/avisar/<int:mesa>/<int:pessoa>/', views_da_loja.avisar_pessoa, name='avisar_pessoa'),
    path('l/<slug:slug>/ajustes/', views_da_loja.ajustes, name='ajustes'),
    path('l/<slug:slug>/ajustes/semana/', views_da_loja.semana, name='semana'),
    path('l/<slug:slug>/ajustes/datas/<int:pk>/remover/', views_da_loja.remover_data, name='remover_data'),
    # O acervo: primeiro para quem joga, depois para a equipe.
    path('l/<slug:slug>/jogos/', views_do_acervo.perguntas, name='jogos'),
    path('l/<slug:slug>/jogos/todos/', views_do_acervo.todos, name='jogos_todos'),
    path('l/<slug:slug>/jogos/j/<slug:jogo>/', views_do_acervo.jogo, name='jogo'),
    path('l/<slug:slug>/acervo/', views_do_acervo.cuidar, name='acervo'),
    path('l/<slug:slug>/acervo/adicionar/', views_do_acervo.adicionar, name='acervo_adicionar'),
    path('l/<slug:slug>/acervo/colar/', views_do_acervo.colar, name='acervo_colar'),
    path('l/<slug:slug>/acervo/<int:pk>/', views_do_acervo.editar, name='acervo_editar'),
    path('l/<slug:slug>/acervo/<int:pk>/mudar/', views_do_acervo.mudar, name='acervo_mudar'),
    path('m/<int:pk>/', views.mesa, name='mesa'),
    path('m/<int:pk>/entrar/', views.entrar, name='entrar'),
    path('m/<int:pk>/sair/', views.sair, name='sair'),
    path('m/<int:pk>/cancelar/', views.cancelar, name='cancelar'),
    path('m/<int:pk>/celular/', views.celular, name='celular'),
    # O token (letras, números, - e _) vai no QR code da mesa.
    path('m/<int:pk>/checkin/<slug:token>/', views.checkin, name='checkin'),
    path('m/<int:pk>/qr/', views.qr_da_mesa, name='qr_da_mesa'),
    path('m/<int:pk>/qr/presenca/', views.presenca_da_mesa, name='presenca_da_mesa'),
    path('m/<int:pk>/quem-organiza/', views_da_loja.falar_com_quem_organiza, name='falar_com_quem_organiza'),
    path('minhas-mesas/', views.minhas_mesas, name='minhas_mesas'),
    path('meus-jogos/', views.meus_jogos, name='meus_jogos'),
    path('criar-mesa/', views.criar_mesa, name='criar_mesa'),
    path('criar-mesa/estimativa/', views.estimativa_da_mesa, name='estimativa_da_mesa'),
    # Catálogo dos componentes de template, só para a equipe do site (is_staff).
    path('componentes/', views.componentes, name='componentes'),
]
