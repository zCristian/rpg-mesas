/*
 * Criar mesa, numa loja com acervo: as sugestões de jogo são as da loja ou, com
 * "Eu levo o jogo", as do site todo. O tipo (RPG ou tabuleiro) só é perguntado
 * para um jogo que o site não conhece.
 *
 * A lista é nossa, e não a do navegador (<datalist>): no celular, ela some ou
 * quase não se vê (2026-12-27). O <datalist> fica na página como a fonte dos
 * nomes, e volta a valer sozinho sem JavaScript.
 */
const jogo = document.getElementById('id_jogo');
const tipo = document.querySelector('.so-se-levo');

/* "Café  Express!" → "cafe express", como em mesas/acervo.py (chave). */
const chave = (nome) => nome.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
  .replace(/[^a-z0-9]+/g, ' ').trim();

const nomesDe = (deQuem) => [...document.getElementById(`jogos-${deQuem}`).options].map((opcao) => opcao.value);
const nomes = { loja: nomesDe('loja'), eu: nomesDe('eu') };
const conhecidos = new Set(nomes.eu.map(chave));
const deQuem = () => document.querySelector('[name="de_quem"]:checked')?.value ?? 'loja';

function perguntarOTipo() {
  const nome = chave(jogo.value);
  tipo.hidden = !nome || conhecidos.has(nome);
}

const lista = document.createElement('ul');
lista.id = 'sugestoes-de-jogo';
lista.className = 'sugestoes';
lista.setAttribute('role', 'listbox');
lista.setAttribute('aria-label', 'Jogos');
lista.hidden = true;
jogo.after(lista);
jogo.removeAttribute('list');
for (const [nome, valor] of Object.entries({
  role: 'combobox', 'aria-autocomplete': 'list', 'aria-expanded': 'false', 'aria-controls': lista.id,
})) jogo.setAttribute(nome, valor);

/* O nome exato, os que começam com o que foi escrito e os que têm uma palavra que começa assim.
   Um pedaço no meio da palavra ("tan" em Catan) só vale quando não há nada melhor. */
function encontrados() {
  const procurado = chave(jogo.value);
  const todos = nomes[deQuem()];
  if (!procurado) return todos;
  const ordem = (nome) => {
    if (nome === procurado) return 0;
    if (nome.startsWith(procurado)) return 1;
    return ` ${nome}`.includes(` ${procurado}`) ? 2 : 3;
  };
  const achados = todos.map((nome) => [ordem(chave(nome)), nome]).filter(([lugar]) => lugar < 3)
    .sort((a, b) => a[0] - b[0]).map(([, nome]) => nome);
  return achados.length ? achados : todos.filter((nome) => chave(nome).includes(procurado));
}

function marcar(opcao) {
  lista.querySelector('[aria-selected="true"]')?.setAttribute('aria-selected', 'false');
  if (opcao) {
    opcao.setAttribute('aria-selected', 'true');
    opcao.scrollIntoView({ block: 'nearest' });
    jogo.setAttribute('aria-activedescendant', opcao.id);
  } else {
    jogo.removeAttribute('aria-activedescendant');
  }
}

function fechar() {
  lista.hidden = true;
  jogo.setAttribute('aria-expanded', 'false');
  marcar(null);
}

function abrir(achados = encontrados()) {
  marcar(null);
  lista.replaceChildren(...achados.map((nome, n) => {
    const opcao = document.createElement('li');
    opcao.id = `sugestao-${n}`;
    opcao.setAttribute('role', 'option');
    opcao.setAttribute('aria-selected', 'false');
    opcao.textContent = nome;
    return opcao;
  }));
  lista.scrollTop = 0;
  lista.hidden = !achados.length;
  jogo.setAttribute('aria-expanded', String(!lista.hidden));
}

function escolher(opcao) {
  jogo.value = opcao.textContent;
  fechar();
  perguntarOTipo();
  jogo.dispatchEvent(new Event('change', { bubbles: true })); // o HTMX refaz a estimativa
}

/* Ao tocar no campo aparecem todos: dá para escolher sem escrever, ou trocar o já escolhido. */
function mostrarTodos() {
  if (!lista.hidden) return;
  const escolhido = nomes[deQuem()].some((nome) => chave(nome) === chave(jogo.value));
  abrir(escolhido ? nomes[deQuem()] : undefined);
  // No celular, o teclado cobre metade da tela: o campo sobe, e a lista cabe embaixo dele.
  if (matchMedia('(pointer: coarse)').matches) jogo.closest('.campo').scrollIntoView({ block: 'start' });
}

jogo.addEventListener('focus', mostrarTodos);
jogo.addEventListener('click', mostrarTodos);
jogo.addEventListener('blur', fechar);
jogo.addEventListener('input', () => {
  perguntarOTipo();
  abrir();
});
jogo.addEventListener('keydown', (evento) => {
  const marcada = lista.querySelector('[aria-selected="true"]');
  if (evento.key === 'ArrowDown' || evento.key === 'ArrowUp') {
    evento.preventDefault();
    if (lista.hidden) mostrarTodos();
    const desce = evento.key === 'ArrowDown';
    marcar((desce ? marcada?.nextElementSibling : marcada?.previousElementSibling)
      ?? (desce ? lista.firstElementChild : lista.lastElementChild));
  } else if (evento.key === 'Enter' && marcada) {
    evento.preventDefault(); // escolhe o jogo, sem enviar o formulário
    escolher(marcada);
  } else if (evento.key === 'Escape') {
    fechar();
  }
});
lista.addEventListener('mousedown', (evento) => evento.preventDefault()); // o campo não perde o foco antes do toque valer
lista.addEventListener('click', ({ target }) => {
  const opcao = target.closest('[role="option"]');
  if (!opcao) return;
  escolher(opcao);
  jogo.blur(); // no celular, guarda o teclado
});

document.addEventListener('change', ({ target }) => {
  if (target.name === 'de_quem') perguntarOTipo();
});
perguntarOTipo();
