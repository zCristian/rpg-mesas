# RPG Mesas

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

## Dados da demo

```bash
python manage.py seed_demo            # loja Dalaran, agenda da semana, jogadores e histórico
python manage.py seed_demo --recriar  # gera de novo com as datas de hoje (rodar perto da apresentação)
python manage.py seed_demo --se-vazio # só cria se a loja demo estiver vazia (usado no início do servidor)
```

As datas são relativas ao dia em que o comando roda. Os usuários da demo não têm senha; para entrar no admin, use o seu `createsuperuser`.

Em produção, a agenda envelhece com o tempo. Para atualizá-la sem terminal: no admin, em **Lojas**, marque a Dalaran Games, escolha a ação **"Atualizar as datas da demo para esta semana"** e clique em **Executar**. A ação faz o mesmo que o `seed_demo --recriar`: apaga as mesas, inscrições e eventos fictícios da loja e gera tudo de novo a partir de hoje. A loja e os usuários continuam. Ela só funciona na loja de demonstração.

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

`DEBUG` fica ausente (falso). O domínio `.up.railway.app` chega sozinho em `RAILWAY_PUBLIC_DOMAIN`; um domínio próprio vai em `ALLOWED_HOSTS` e `CSRF_TRUSTED_ORIGINS`.

Para testar o modo produção localmente: `DEBUG=False SECURE_SSL_REDIRECT=False PORT=8000 sh bin/iniciar.sh`.

## Estrutura
- `config/`: configurações do projeto (settings, urls)
- `contas/`: modelo de usuário e o comando `garantir_admin`
- `bin/iniciar.sh`: início do servidor em produção
- `mesas/`: app principal (lojas, mesas, inscrições); regras de negócio em `mesas/services.py`
- `templates/`: templates compartilhados (`base.html`)

## Testes

```bash
python manage.py test
```

## Instalar uma nova dependência
```bash
pip install <pacote>
pip freeze > requirements.txt
```
