/*
 * O − e o + dos campos em passos (<c-campo ... passos />): andam um número, ou
 * uma opção da lista, e avisam o campo da mudança, como se a pessoa tivesse
 * mexido nele (é o que faz o HTMX atualizar a estimativa de criar mesa).
 */
document.addEventListener('click', (evento) => {
  const botao = evento.target.closest('[data-passo]');
  if (!botao) return;
  const campo = botao.parentElement.querySelector('input, select');
  const passo = Number(botao.dataset.passo);
  const antes = campo.value;
  if (campo.tagName === 'SELECT') {
    const ultima = campo.options.length - 1;
    campo.selectedIndex = Math.min(Math.max(campo.selectedIndex + passo, 0), ultima);
  } else if (passo > 0) {
    campo.stepUp();
  } else {
    campo.stepDown();
  }
  if (campo.value !== antes) campo.dispatchEvent(new Event('change', { bubbles: true }));
});
