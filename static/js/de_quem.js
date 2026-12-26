/*
 * Criar mesa, numa loja com acervo: as sugestões de jogo são as da loja ou, com
 * "Eu levo o jogo", as do site todo. O tipo (RPG ou tabuleiro) só é perguntado
 * para um jogo que o site não conhece.
 */
const jogo = document.getElementById('id_jogo');
const tipo = document.querySelector('.so-se-levo');

const conhecidos = new Set([...document.getElementById('jogos-eu').options].map((opcao) => opcao.value.toLowerCase()));

function perguntarOTipo() {
  const nome = jogo.value.trim().toLowerCase();
  tipo.hidden = !nome || conhecidos.has(nome);
}

document.addEventListener('change', ({ target }) => {
  if (target.name === 'de_quem') jogo.setAttribute('list', `jogos-${target.value}`);
});
jogo.addEventListener('input', perguntarOTipo);
perguntarOTipo();
