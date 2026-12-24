/*
 * No perfil, a peça grande muda de cor ao toque, antes de salvar.
 * Sem JavaScript, ela muda depois de salvar.
 */
const minhaPeca = document.querySelector('[data-minha-peca] .assento-peca');

function mostrarCor() {
  const escolhida = document.querySelector('.escolher-cor input:checked');
  if (!minhaPeca || !escolhida) return;
  minhaPeca.className = `assento-peca peca-cor-${escolhida.value}`;
}

document.querySelector('.escolher-cor')?.addEventListener('change', mostrarCor);
// Ao voltar para a página, ou com um erro no nome, o navegador mantém a cor marcada e não salva.
addEventListener('pageshow', mostrarCor);
