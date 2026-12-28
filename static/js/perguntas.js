/*
 * "O que jogar?": abre as três perguntas por cima da lista (<dialog>, em
 * mesas/templates/mesas/jogos.html). O HTMX troca a janela junto com a lista, e
 * por isso ela é procurada a cada toque. Sem JavaScript, o botão é um link para a
 * mesma página com as perguntas à vista.
 */
const perguntas = () => document.querySelector('[data-perguntas]');

document.addEventListener('click', (evento) => {
  const { target } = evento;
  if (target.closest('[data-abrir-perguntas]')) {
    evento.preventDefault();
    perguntas().close(); // já aberta pelo endereço (?perguntas=1): abre de novo, agora por cima
    perguntas().showModal();
  } else if (target.closest('[data-fechar-perguntas]') || target === perguntas()) { // a própria janela é o fundo escuro
    evento.preventDefault();
    perguntas().close();
  }
});

document.addEventListener('submit', ({ target }) => {
  if (perguntas()?.contains(target)) perguntas().close();
});
