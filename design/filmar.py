"""
Filma o site a partir de um roteiro e monta o vídeo, com legendas.

    .venv/bin/python design/filmar.py design/video/entrar-na-mesa.json
    .venv/bin/python design/filmar.py design/video/entrar-na-mesa.json --so-montar

1. Copia o banco local e refaz a demo na cópia: o banco de verdade não muda.
2. Abre o site na cópia e filma quadro a quadro, como num celular, no Chrome.
3. Põe a filmagem no modelo (design/video/modelo.html) e gera o MP4 com o HyperFrames.

Sai em design/video/saida/<roteiro>.mp4. Com --so-montar, usa a última filmagem:
serve para mudar só os textos. Precisa de: pip install playwright; Node e ffmpeg
no PATH; npm install em design/video/.

O roteiro é um JSON. Cada cena tem uma legenda e as ações, na ordem:
    {"abrir": "/caminho/"}    {"espera": 1.5}
    {"rolar": "seletor"}      {"tocar": "seletor"}
    {"chega": ["Nome Sobrenome", "18:41"]}    alguém faz check-in, com a tela do QR aberta

Opcionais, no começo do roteiro:
    "agora": "2027-01-07T18:50"    o dia e a hora do site no filme; a demo é gerada na véspera
    "da_loja": true                quem usa o site é da equipe da loja
    "entra_antes": {"pessoa": "Nome Sobrenome", "mesa": "começo do título"}
    "aviso": "texto"               embaixo do celular: o painel e o QR não têm a faixa "Demonstração"
"""
import argparse
import html
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

RAIZ = Path(__file__).resolve().parent.parent
PASTA = RAIZ / 'design' / 'video'
SAIDA = PASTA / 'saida'
QPS = 30
TELA = {'width': 390, 'height': 844}  # a proporção é a do celular do modelo.html

# O dedo: um círculo por cima da página, que não recebe o toque.
DEDO = """([x, y, tamanho, opacidade]) => {
  let d = document.getElementById('dedo-do-filme');
  if (!d) {
    d = document.createElement('div');
    d.id = 'dedo-do-filme';
    d.style.cssText = 'position:fixed;z-index:99999;width:52px;height:52px;margin:-26px 0 0 -26px;' +
      'border-radius:50%;background:rgba(28,27,46,.38);border:2px solid rgba(255,255,255,.9);pointer-events:none';
    document.documentElement.append(d);
  }
  d.style.left = x + 'px'; d.style.top = y + 'px';
  d.style.transform = `scale(${tamanho})`; d.style.opacity = opacidade;
}"""

# As animações da página andam um quadro por foto, e não no relógio do computador.
AVANCAR = """(ms) => {
  let vivas = 0;
  for (const a of document.getAnimations()) {
    if (a.playState === 'finished') continue;
    const fim = a.effect.getComputedTiming().endTime;
    a.pause();
    const t = (a.currentTime || 0) + ms;
    if (t >= fim) a.finish(); else { a.currentTime = t; vivas++; }
  }
  return vivas;
}"""


# O HTMX traz quem chegou: a peça só começa a subir quando a câmera avança.
SEGURAR = """() => document.body.addEventListener('htmx:afterSettle',
  () => document.getAnimations().forEach(a => a.pause()))"""


class Relogio:
    """O relógio do Django, adiantado ou atrasado: o site acha que é o dia do filme."""

    def __init__(self):
        from django.utils import timezone
        self.de_verdade = timezone.now
        self.diferenca = timedelta()
        timezone.now = lambda: self.de_verdade() + self.diferenca

    def acertar(self, momento):
        self.diferenca = momento - self.de_verdade()


def hora_do_filme(roteiro):
    if 'agora' in roteiro:
        return datetime.fromisoformat(roteiro['agora']).replace(tzinfo=ZoneInfo('America/Sao_Paulo'))


def suave(t):
    return t * t * (3 - 2 * t)


class Camera:
    def __init__(self, pagina, arquivo, momento):
        self.momento = momento
        self.pagina = pagina
        self.quadros = 0
        self.ultima = None
        self.ffmpeg = subprocess.Popen(
            ['ffmpeg', '-y', '-loglevel', 'error', '-f', 'image2pipe', '-c:v', 'png', '-framerate', str(QPS),
             '-i', '-', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '12', '-g', str(QPS),
             '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(arquivo)],
            stdin=subprocess.PIPE,
        )

    @property
    def segundos(self):
        return self.quadros / QPS

    def foto(self):
        self.ultima = self.pagina.screenshot(type='png')
        self.repetir(1)

    def repetir(self, vezes):
        for _ in range(vezes):
            self.ffmpeg.stdin.write(self.ultima)
        self.quadros += vezes

    def espera(self, segundos):
        faltam = round(segundos * QPS)
        # Fotografa só enquanto algo se mexe; depois, repete a última foto.
        while faltam > 0:
            vivas = self.pagina.evaluate(AVANCAR, 1000 / QPS)
            self.foto()
            faltam -= 1
            if not vivas:
                break
        self.repetir(faltam)

    def abrir(self, url):
        self.pagina.goto(url, wait_until='networkidle')
        self.pagina.evaluate('document.fonts.ready')

    def rolar(self, seletor):
        """Rola até o elemento ficar no meio da tela."""
        de, ate = self.pagina.locator(seletor).first.evaluate("""e => {
          const r = e.getBoundingClientRect(), max = document.documentElement.scrollHeight - innerHeight;
          return [scrollY, Math.max(0, Math.min(max, scrollY + r.top + r.height / 2 - innerHeight / 2))];
        }""")
        passos = max(12, round(min(1.4, 0.5 + abs(ate - de) / 700) * QPS))
        if abs(ate - de) < 2:
            return
        for n in range(1, passos + 1):
            self.pagina.evaluate("y => scrollTo({top: y, behavior: 'instant'})", de + (ate - de) * suave(n / passos))
            self.foto()

    def tocar(self, seletor):
        alvo = self.pagina.locator(seletor).first
        caixa = alvo.bounding_box()
        x, y = caixa['x'] + caixa['width'] / 2, caixa['y'] + caixa['height'] / 2
        if not 0 < y < TELA['height']:
            sys.exit(f'{seletor} está fora da tela: falta um "rolar" antes no roteiro.')
        for n in range(1, 9):
            self.pagina.evaluate(DEDO, [x, y, 1.6 - 0.6 * suave(n / 8), n / 8])
            self.foto()
        self.pagina.mouse.move(x, y)
        self.pagina.mouse.down()
        self.pagina.evaluate(DEDO, [x, y, 0.8, 1])
        self.espera(0.25)
        self.pagina.evaluate("document.getElementById('dedo-do-filme').remove()")
        antes = self.pagina.url
        self.pagina.mouse.up()
        # Um link troca de página; um botão do HTMX troca só um pedaço dela.
        if alvo.count() and alvo.evaluate("e => e.matches('a[href]:not([hx-get])')"):
            self.pagina.wait_for_url(lambda u: u != antes)
        self.pagina.wait_for_load_state('networkidle')
        self.pagina.wait_for_function("!document.querySelector('.htmx-request, .htmx-swapping, .htmx-settling')")

    def chega(self, quem):
        """Alguém faz check-in de verdade, e a tela do QR descobre sozinha (o HTMX pergunta a cada 5 s)."""
        from mesas import services
        from mesas.models import Inscricao
        nome, hora = quem
        mesa_id = int(self.pagina.url.split('/m/')[1].split('/')[0])
        na_mesa = {i.usuario.get_full_name(): i for i in
                   Inscricao.objects.select_related('mesa', 'usuario').filter(mesa=mesa_id, status='confirmado')}
        if nome not in na_mesa:
            sys.exit(f'{nome} não tem lugar na mesa. Quem tem: {", ".join(na_mesa)}.')
        inscricao = na_mesa[nome]
        momento = datetime.combine(self.momento.date(), datetime.strptime(hora, '%H:%M').time(), self.momento.tzinfo)
        self.pagina.evaluate(SEGURAR)
        services.fazer_checkin(inscricao.mesa, inscricao.usuario, inscricao.mesa.checkin_token, agora=momento)
        self.pagina.wait_for_function(
            "id => !document.getElementById(id).classList.contains('assento-aguarda')", arg=f'chegada-{inscricao.pk}')

    def fechar(self):
        self.ffmpeg.stdin.close()
        if self.ffmpeg.wait():
            sys.exit('O ffmpeg não conseguiu gravar a filmagem.')


def preparar_banco(pasta, roteiro):
    """A demo de hoje numa cópia do banco, com quem vai aparecer usando o site."""
    copia = pasta / 'filme.sqlite3'
    original = sqlite3.connect(f'file:{RAIZ / "db.sqlite3"}?mode=ro', uri=True)
    destino = sqlite3.connect(copia)
    original.backup(destino)
    original.close()
    destino.close()

    os.environ.update(DATABASE_URL=f'sqlite:///{copia}', DJANGO_SETTINGS_MODULE='config.settings', DEBUG='True',
                      DJANGO_ALLOW_ASYNC_UNSAFE='true')  # o Playwright roda num laço assíncrono
    sys.path.insert(0, str(RAIZ))
    relogio, momento = Relogio(), hora_do_filme(roteiro)
    if momento:
        relogio.acertar(momento - timedelta(days=1))
    import django
    django.setup()
    from django.conf import settings
    from django.contrib.auth import get_user_model
    from django.core.management import call_command
    from django.db import connection
    from django.test import Client
    if Path(connection.settings_dict['NAME']) != copia:
        sys.exit('O Django não abriu a cópia do banco: parei antes de mudar qualquer coisa.')
    call_command('migrate', verbosity=0)
    with open(os.devnull, 'w') as nada:
        call_command('seed_demo', recriar=True, stdout=nada)

    def criar(nome):
        primeiro, sobrenome = nome.split(' ', 1)
        return get_user_model().objects.create(username=f'filme-{primeiro}', first_name=primeiro, last_name=sobrenome,
                                               celular_respondido=True)

    from django.utils import timezone

    from mesas import services
    from mesas.models import Loja, LojaMembro, Mesa
    loja = Loja.objects.get(demonstracao=True)
    usuario = criar(roteiro['pessoa'])
    if roteiro.get('da_loja'):
        LojaMembro.objects.create(loja=loja, usuario=usuario)
    if 'entra_antes' in roteiro:
        mesa = Mesa.objects.get(jogo__nome=roteiro['entra_antes']['mesa'], inicio__gt=timezone.now())
        services.entrar_na_mesa(mesa, criar(roteiro['entra_antes']['pessoa']))
    if momento:
        relogio.acertar(momento)
        # A demo já "é de hoje": sem isto, a primeira página aberta faria tudo de novo.
        Loja.objects.filter(pk=loja.pk).update(demo_renovada_em=momento.date())
    cliente = Client()
    cliente.force_login(usuario)
    return cliente.cookies[settings.SESSION_COOKIE_NAME].value, settings.SESSION_COOKIE_NAME


def servir(porta, agora):
    """O site, no processo separado que o abrir_site começa, com o relógio do filme."""
    sys.path.insert(0, str(RAIZ))
    if agora:
        Relogio().acertar(datetime.fromisoformat(agora))
    from django.core.management import execute_from_command_line
    execute_from_command_line(['manage.py', 'runserver', '--noreload', f'127.0.0.1:{porta}'])


def abrir_site(registro, momento):
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        porta = s.getsockname()[1]
    site = subprocess.Popen(
        [sys.executable, __file__, '--servir', str(porta), momento.isoformat() if momento else ''],
        stdout=registro, stderr=registro,
        env={**os.environ, 'RAILWAY_PUBLIC_DOMAIN': '127.0.0.1'},  # sem isto, o rodapé diz "teste"
    )
    url = f'http://127.0.0.1:{porta}'
    for _ in range(100):
        try:
            urllib.request.urlopen(url, timeout=5)
            return site, url
        except (urllib.error.URLError, ConnectionError):
            if site.poll() is not None:
                break
            time.sleep(0.2)
    site.kill()
    sys.exit('O site não abriu na cópia do banco.')


def filmar(roteiro, arquivo):
    """Grava as cenas e devolve em que segundo cada uma começa e termina."""
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory() as pasta, open(SAIDA / 'site.log', 'w') as registro:
        sessao, cookie = preparar_banco(Path(pasta), roteiro)
        momento = hora_do_filme(roteiro)
        site, url = abrir_site(registro, momento)
        try:
            with sync_playwright() as p:
                navegador = p.chromium.launch(channel='chrome')
                contexto = navegador.new_context(
                    viewport=TELA, device_scale_factor=2, is_mobile=True, has_touch=True,
                    locale='pt-BR', timezone_id='America/Sao_Paulo', service_workers='block',
                )
                contexto.add_cookies([{'name': cookie, 'value': sessao, 'url': url}])
                # As perguntas do site (celular e avisos) já respondidas: elas não são a história.
                contexto.add_init_script("localStorage.setItem('avisos-agora-nao', '1')")
                pagina = contexto.new_page()
                pagina.set_default_timeout(10000)
                camera, tempos = Camera(pagina, arquivo, momento), []
                for cena in roteiro['cenas']:
                    inicio = camera.segundos
                    for acao in cena['acoes']:
                        (nome, valor), = acao.items()
                        if nome == 'abrir':
                            camera.abrir(url + valor)
                        elif nome in ('espera', 'rolar', 'tocar', 'chega'):
                            getattr(camera, nome)(valor)
                        else:
                            sys.exit(f'Ação desconhecida no roteiro: {nome}')
                    tempos.append([inicio, camera.segundos])
                camera.fechar()
                navegador.close()
        finally:
            site.terminate()
            site.wait()
    return tempos


def texto(t):
    """O texto do roteiro em HTML: *entre asteriscos* sai na cor do site."""
    partes = html.escape(t).replace('\n', '<br>').split('*')
    return ''.join(f'<em>{p}</em>' if n % 2 else p for n, p in enumerate(partes))


def montar(roteiro, filmagem, tempos, destino):
    projeto = SAIDA / 'projeto'
    if projeto.exists():
        shutil.rmtree(projeto)
    (projeto / 'assets').mkdir(parents=True)
    for origem in (filmagem, RAIZ / 'static/fontes/rubik.woff2', RAIZ / 'design/logo/vai-rolar-palavra.svg',
                   PASTA / 'node_modules/gsap/dist/gsap.min.js'):
        shutil.copy(origem, projeto / 'assets' / ('filme.mp4' if origem == filmagem else origem.name))

    abre, fecha = roteiro['abertura'], roteiro['fechamento']
    comeca, dura = abre['segundos'], tempos[-1][1]
    legendas = ''.join(
        f'<div id="legenda-{n}" class="clip legenda" data-start="{comeca + de:.3f}" '
        f'data-duration="{ate - de:.3f}" data-track-index="2"><p><span>{texto(cena["legenda"])}</span></p></div>\n'
        for n, (cena, (de, ate)) in enumerate(zip(roteiro['cenas'], tempos), 1)
    )
    aviso = ''
    if 'aviso' in roteiro:
        aviso = (f'<div id="aviso" class="clip aviso" data-start="{comeca:.3f}" data-duration="{dura:.3f}" '
                 f'data-track-index="3">{texto(roteiro["aviso"])}</div>')
    pagina = (PASTA / 'modelo.html').read_text()
    for chave, valor in {
        'TITULO': html.escape(roteiro['titulo']), 'ABERTURA': texto(abre['texto']),
        'FECHAMENTO': texto(fecha['texto']), 'LEGENDAS': legendas, 'AVISO': aviso,
        'COMECA': f'{comeca:.3f}', 'DURA': f'{dura:.3f}', 'ACABA': f'{comeca + dura:.3f}',
        'FIM': f'{fecha["segundos"]:.3f}', 'TOTAL': f'{comeca + dura + fecha["segundos"]:.3f}',
    }.items():
        pagina = pagina.replace('{{' + chave + '}}', valor)
    (projeto / 'index.html').write_text(pagina)

    ambiente = {**os.environ, 'HYPERFRAMES_NO_TELEMETRY': '1', 'DO_NOT_TRACK': '1'}
    comando = str(PASTA / 'node_modules/.bin/hyperframes')
    subprocess.run([comando, 'lint'], cwd=projeto, env=ambiente, check=True)
    subprocess.run([comando, 'render', '--quality', 'looks', '--workers', '3', '--quiet', '-o', str(destino)], cwd=projeto, env=ambiente, check=True)


def main():
    opcoes = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    opcoes.add_argument('roteiro', type=Path)
    opcoes.add_argument('--so-filmar', action='store_true')
    opcoes.add_argument('--so-montar', action='store_true')
    args = opcoes.parse_args()

    roteiro = json.loads(args.roteiro.read_text())
    SAIDA.mkdir(exist_ok=True)
    filmagem = SAIDA / f'{args.roteiro.stem}-filmagem.mp4'
    marcas = filmagem.with_suffix('.json')
    if not args.so_montar:
        inicio = time.monotonic()
        marcas.write_text(json.dumps(filmar(roteiro, filmagem)))
        print(f'Filmagem pronta em {time.monotonic() - inicio:.0f} s: {filmagem}')
    if not args.so_filmar:
        destino = SAIDA / f'{args.roteiro.stem}.mp4'
        tempos = json.loads(marcas.read_text())
        if len(tempos) != len(roteiro['cenas']):
            sys.exit('O número de cenas mudou: filme de novo, sem --so-montar.')
        montar(roteiro, filmagem, tempos, destino)
        print(f'Vídeo pronto: {destino}')


if __name__ == '__main__':
    if sys.argv[1:2] == ['--servir']:
        servir(*sys.argv[2:])
    else:
        main()
