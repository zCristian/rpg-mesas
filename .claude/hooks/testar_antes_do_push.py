#!/usr/bin/env python3
"""Roda os testes antes de cada `git push` do Claude Code e barra o envio se algum falhar.

Enviar para a `main` publica o site, e não há outra conferência no caminho. O Claude
Code chama este arquivo antes de todo comando do terminal (.claude/settings.json) e
manda o comando em JSON. Sair com 0 deixa passar; com 2, barra e mostra o texto.

Testa o que está na pasta agora, mesmo que o envio seja de outro ramo. Um "git push"
citado num texto também roda os testes: custa uns 8 segundos e não atrapalha.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
PYTHON = RAIZ / '.venv/bin/python'
LIMITE = 80  # segundos por rodada; as duas cabem no "timeout" do settings.json, que deixaria o envio passar

OPCAO = r'''\s+(?:-[cC]\s+(?:"[^"]*"|'[^']*'|\S+)|--?[\w-]+(?:=\S+)?)'''
PUSH = re.compile(rf'(?<![\w-])git(?:{OPCAO})*\s+push(?![\w-])')


def e_envio(comando):
    return bool(PUSH.search(comando.replace('\\\n', ' ')))


def barrar(texto):
    print(texto, file=sys.stderr)
    sys.exit(2)


def testar(*opcoes):
    try:
        teste = subprocess.run(
            [PYTHON, 'manage.py', 'test', *opcoes],
            cwd=RAIZ, capture_output=True, text=True, timeout=LIMITE,
        )
    except subprocess.TimeoutExpired:
        barrar(f'Envio barrado: os testes passaram de {LIMITE} segundos.')
    return teste.returncode, teste.stdout + teste.stderr


def main():
    comando = json.load(sys.stdin).get('tool_input', {}).get('command', '')
    if not e_envio(comando):
        return
    if not PYTHON.exists():
        barrar(f'Envio barrado: não achei {PYTHON} para rodar os testes.')
    falhou, _ = testar('--parallel', '4')
    if not falhou:
        return
    # Em paralelo, o Django não consegue mostrar qual teste falhou: repete em série (uns 20 s).
    falhou, saida = testar()
    falhas = re.findall(r'^(?:FAIL|ERROR): .*', saida, re.M)
    barrar('\n'.join([
        'Envio barrado: os testes falharam. Corrija a causa antes de enviar.' if falhou else
        'Envio barrado: os testes falharam em paralelo e passaram em série. Algum depende de outro.',
        *falhas[:20], '', *saida.strip().splitlines()[-15:],
    ]))


if __name__ == '__main__':
    main()
