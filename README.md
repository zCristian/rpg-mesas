# Vai Rolar

App para lojas de jogos organizarem mesas presenciais de RPG e tabuleiro: agenda, inscrição, check-in e painel da loja.

Documentação do produto: vault Obsidian em `~/Documents/projetos/cristian/RPG Mesas/`.

## Rodar localmente

```bash
cd ~/Documents/projetos/rpg-mesas
source .venv/bin/activate          # ativa o ambiente virtual
pip install -r requirements.txt    # instala as dependências
cp .env.example .env               # só na primeira vez; depois preencha a SECRET_KEY
python manage.py migrate           # cria/atualiza o banco local (SQLite)
python manage.py createsuperuser   # cria um usuário admin (só na primeira vez)
python manage.py runserver         # abre em http://127.0.0.1:8000
```

Para gerar a `SECRET_KEY` do `.env`:

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Painel administrativo: http://127.0.0.1:8000/admin

## Entrar no site

Não há senha. Em produção, só pelo Google. No computador local, também por código no e-mail: em **Entrar**, digite um e-mail (o de um usuário da demo, como `bruno.almeida@example.com`, ou crie uma conta) e o código de 6 dígitos aparece no terminal do `runserver`. O botão do Google só aparece com `GOOGLE_CLIENT_ID` e `GOOGLE_CLIENT_SECRET` no `.env`.

## Dados da demo

```bash
python manage.py seed_demo            # loja Dalaran, agenda da semana, jogadores e histórico
python manage.py seed_demo --recriar  # do zero: apaga tudo da loja demo, até as mesas de teste
python manage.py seed_demo --renovar  # se for outro dia, traz a agenda para hoje (o site faz sozinho)
python manage.py seed_demo --se-vazio # só cria se a loja demo estiver vazia (usado no início do servidor)
```

As datas são relativas ao dia em que o comando roda. Os usuários da demo não têm senha; para entrar no admin, use o seu `createsuperuser`. Localmente, dá para entrar no site como qualquer um deles pelo código no e-mail (veja acima).

A agenda da demo se renova sozinha: a primeira visita de cada dia à agenda, à página inicial ou ao painel gera tudo de novo, com datas a partir de hoje (`mesas/demo.py`). As mesas de exemplo voltam ao que eram, no mesmo endereço. Fica o que é de pessoas de verdade: a mesa que alguém criou, até passar, os eventos cadastrados e o que a equipe mudou na loja.

Para apagar também as mesas de teste, antes de uma apresentação: no admin, em **Lojas**, marque a Dalaran Games, escolha a ação **"Refazer as mesas de exemplo e apagar as de teste"** e clique em **Executar** (o mesmo que `seed_demo --recriar`). A loja e os usuários continuam. Se a loja virar de verdade, basta desmarcar "demonstração" nela: nada disso mexe mais na agenda.

## Configuração

Tudo que muda entre o computador local e a produção vem de variáveis de ambiente (`SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `DATABASE_URL`). Localmente elas ficam no `.env`, que não vai para o git; o `.env.example` explica cada uma.

## Produção (Railway)

O site roda no [Railway](https://railway.com) em https://rpg-mesas-production.up.railway.app, publicado a cada push na `main` do GitHub. O Railway monta a imagem com o Railpack (Python da `.python-version`, dependências do `requirements.txt`) e inicia o servidor com `bin/iniciar.sh` (definido no `railpack.json`). A cada início, o script:

1. coleta os arquivos estáticos (`collectstatic`);
2. aplica as migrações (`migrate`);
3. cria o admin pelas variáveis `DJANGO_SUPERUSER_*`, se ele ainda não existir (`garantir_admin`);
4. cria os dados da demo, se a loja demo estiver vazia (`seed_demo --se-vazio`);
5. sobe o `gunicorn`.

Variáveis do serviço web no Railway:

| Variável | Valor |
|---|---|
| `SECRET_KEY` | chave nova, só da produção |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` (referência ao banco do projeto) |
| `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_PASSWORD`, `DJANGO_SUPERUSER_EMAIL` | só no primeiro deploy; depois apague a senha |
| `AVISOS_PELO_RELOGIO` | `True` liga o lembrete 3h antes da mesa e o "check-in aberto" para a equipe da loja. Não deixa o servidor dormir: só num plano sempre ligado |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | do cliente OAuth do Google Cloud (login com o Google) |
| `NOME_DO_RESPONSAVEL` | nome de quem mantém o site, mostrado em `/privacidade/` e `/termos/` (a LGPD pede) |
| `EMAIL_DE_CONTATO` | e-mail para pedidos sobre dados pessoais e denúncias, mostrado em `/privacidade/` e `/termos/` |

`DEBUG` fica ausente (falso), e com ele o login por código no e-mail (`LOGIN_POR_EMAIL`): o Railway bloqueia SMTP nos planos Free e Hobby, e sem domínio próprio os e-mails não chegam. Ligue `LOGIN_POR_EMAIL=True` quando houver domínio e um serviço de e-mail. O domínio `.up.railway.app` chega sozinho em `RAILWAY_PUBLIC_DOMAIN`; um domínio próprio vai em `ALLOWED_HOSTS` e `CSRF_TRUSTED_ORIGINS`.

Para testar o modo produção localmente: `DEBUG=False SECURE_SSL_REDIRECT=False PORT=8000 sh bin/iniciar.sh`.

## Estrutura
- `config/`: configurações do projeto (settings, urls)
- `contas/`: modelo de usuário, perfil e o comando `garantir_admin` (o login é do django-allauth, em `/contas/`)
- `bin/iniciar.sh`: início do servidor em produção
- `mesas/`: app principal (lojas, mesas, inscrições); regras de negócio em `mesas/services.py`
- `templates/`: templates compartilhados (`base.html`), os componentes em `cotton/` (`<c-situacao>`, `<c-cartao.mesa>`...), os ícones desenhados em `icones/` (os dados, em SVG) e as telas do allauth sobrescritas (`account/`, `allauth/`, `socialaccount/`)
- `static/css/`: o CSS em camadas, `base/` (as cores em tokens), `componentes/` (um arquivo por componente) e `paginas/`
- `static/fontes/`: a fonte do site (Rubik, licença OFL), servida pelo próprio site
- `design/previa.html`: a fonte da imagem da prévia do link (`static/img/previa.png`)
- `design/logo/`: o logo em SVG (a palavra, o dado, o dado pequeno e o ícone do aplicativo)
- `design/icones.py`: gera os ícones do aplicativo (PNG) a partir de `design/logo/vai-rolar-aplicativo.svg`
- `/componentes/`: catálogo dos componentes com exemplos, para a equipe do site (entre pelo `/admin/` antes)

## Testes

```bash
python manage.py test
```

## Instalar uma nova dependência
```bash
pip install <pacote>
pip freeze > requirements.txt
```
