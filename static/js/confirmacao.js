/*
 * A pergunta antes de sair ou cancelar, na janela do site (templates/cotton/confirmacao.html).
 * O HTMX avisa (htmx:confirm) antes de abrir a do navegador: aqui ela dá lugar à nossa,
 * e o pedido só segue se a pessoa confirmar. Sem este arquivo, vale a do navegador.
 */

const janela = document.querySelector('[data-confirmacao]');
let seguir = null; // envia o pedido que está esperando a resposta

document.addEventListener('htmx:confirm', (evento) => {
  const { elt, question, issueRequest } = evento.detail;
  if (!question || !janela.showModal) return; // o evento vem em todo pedido, com ou sem pergunta
  evento.preventDefault();
  if (janela.open) return; // toque repetido

  const { pergunta, detalhe } = elt.dataset;
  janela.querySelector('.confirmacao-titulo').textContent = pergunta || question;
  janela.querySelector('.confirmacao-detalhe').textContent = detalhe || '';
  const sim = janela.querySelector('[data-sim]');
  sim.textContent = elt.querySelector('button:not([type="button"])').textContent;
  // O destaque fica no "Voltar", o caminho seguro; no que não tem volta, quem confirma é vermelho.
  const perigo = 'perigo' in elt.dataset;
  sim.classList.toggle('btn-perigo', perigo);
  sim.classList.toggle('btn-light', !perigo);
  const nao = janela.querySelector('[data-nao]');
  nao.classList.toggle('btn-light', perigo);
  nao.classList.toggle('btn-primary', !perigo);
  seguir = () => issueRequest(true); // true: já perguntamos
  janela.showModal();
});

janela.addEventListener('click', ({ target }) => {
  const confirmou = target.closest('[data-sim]');
  // A própria janela só é o alvo quando o toque foi fora dela, no fundo escuro (ver confirmacao.css).
  if (!confirmou && !target.closest('[data-nao]') && target !== janela) return;
  const enviar = confirmou && seguir;
  janela.close(); // devolve o foco ao botão tocado, antes de ele dizer "Enviando…"
  if (enviar) enviar();
});
janela.addEventListener('close', () => { seguir = null; }); // também pelo Esc e pelo "voltar" do Android
