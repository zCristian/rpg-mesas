/*
 * O aviso "Sua borda evoluiu": abre ao entrar na página. Fechar de qualquer jeito
 * ("Depois", o fundo, o Esc, o "voltar" do Android) conta como visto; se o aviso
 * não chegar ao servidor, a janela só aparece de novo na próxima visita.
 */
const borda = document.querySelector('[data-borda]');

borda.addEventListener('click', ({ target }) => {
  if (target === borda || target.closest('[data-depois]')) borda.close();
});
borda.addEventListener('close', () => {
  const formulario = borda.querySelector('form');
  fetch(formulario.action, { method: 'POST', body: new FormData(formulario), redirect: 'manual' }).catch(() => {});
});
borda.showModal();
