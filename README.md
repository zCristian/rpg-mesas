# RPG Mesas

App para lojas de jogos organizarem mesas presenciais de RPG e tabuleiro: agenda, inscrição, check-in e painel da loja.

Documentação do produto: vault Obsidian em `~/Documents/projetos/cristian/RPG Mesas/`.

## Rodar localmente

```bash
cd ~/Documents/projetos/rpg-mesas
source .venv/bin/activate          # ativa o ambiente virtual
python manage.py migrate           # cria/atualiza o banco local (SQLite)
python manage.py createsuperuser   # cria um usuário admin (só na primeira vez)
python manage.py runserver         # abre em http://127.0.0.1:8000
```

Painel administrativo: http://127.0.0.1:8000/admin

## Estrutura
- `config/`: configurações do projeto (settings, urls)
- `mesas/`: app principal (lojas, mesas, inscrições)

## Instalar uma nova dependência
```bash
pip install <pacote>
pip freeze > requirements.txt
```
