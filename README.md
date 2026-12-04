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
```

As datas são relativas ao dia em que o comando roda. Os usuários da demo não têm senha; para entrar no admin, use o seu `createsuperuser`.

## Configuração

Tudo que muda entre o computador local e a produção vem de variáveis de ambiente (`SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `DATABASE_URL`). Localmente elas ficam no `.env`, que não vai para o git; o `.env.example` explica cada uma.

## Estrutura
- `config/`: configurações do projeto (settings, urls)
- `contas/`: modelo de usuário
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
