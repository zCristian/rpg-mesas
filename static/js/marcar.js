/*
 * As mesas marcadas para cancelar, na área da loja (<form data-marcar>):
 * - "cancelar" (a página do dia): a barra no pé diz quantas mesas e quantas pessoas;
 * - "fechar" (fechar uma data): o botão diz o que vai acontecer.
 * Com alguma marcada, escreve a pergunta da janela de confirmação (confirmacao.js).
 * Sem nenhuma, fechar não pergunta: nada se perde.
 */

const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;

function contar(formulario) {
  const caixas = [...formulario.querySelectorAll('[name="mesas"]:not(:disabled)')];
  const marcadas = caixas.filter((caixa) => caixa.checked);
  const mesas = plural(marcadas.length, 'mesa', 'mesas');
  const pessoas = plural(marcadas.reduce((soma, caixa) => soma + Number(caixa.dataset.pessoas), 0), 'pessoa', 'pessoas');

  if (formulario.dataset.marcar === 'cancelar') {
    formulario.querySelector('[data-barra]').hidden = !marcadas.length;
    formulario.querySelector('[data-quantas]').textContent = mesas;
    formulario.querySelector('[data-quem]').textContent = pessoas;
    perguntar(formulario, marcadas.length, `Cancelar ${mesas}?`, `Com ${pessoas}. Não dá para desfazer.`);
    const todas = document.querySelector(`[data-marcar-todas="${formulario.id}"]`);
    if (todas) {
      todas.hidden = caixas.length < 2;
      todas.textContent = caixas.length === marcadas.length ? 'Desmarcar todas' : 'Marcar todas';
    }
  } else {
    const { acao, pergunta } = formulario.querySelector('#atingidas').dataset;
    const botao = formulario.querySelector('[data-enviar]');
    botao.textContent = marcadas.length ? `${acao} e cancelar ${mesas}` : acao;
    botao.classList.toggle('btn-perigo', marcadas.length > 0);
    botao.classList.toggle('btn-primary', !marcadas.length);
    const serao = marcadas.length === 1 ? 'será cancelada' : 'serão canceladas';
    perguntar(formulario, marcadas.length, pergunta, `${mesas} ${serao}, com ${pessoas}. Elas não voltam se você reabrir.`);
  }
}

function perguntar(formulario, sim, pergunta, detalhe) {
  if (!sim) {
    formulario.removeAttribute('hx-confirm');
    return;
  }
  formulario.setAttribute('hx-confirm', `${pergunta} ${detalhe}`);
  formulario.dataset.pergunta = pergunta;
  formulario.dataset.detalhe = detalhe;
}

const contarTodos = () => document.querySelectorAll('form[data-marcar]').forEach(contar);

document.addEventListener('change', ({ target }) => {
  if (target.name === 'mesas') contar(target.form);
});
document.addEventListener('click', ({ target }) => {
  const formulario = document.getElementById(target.dataset?.marcarTodas);
  if (!formulario) return;
  const caixas = [...formulario.querySelectorAll('[name="mesas"]:not(:disabled)')];
  const marcar = caixas.some((caixa) => !caixa.checked);
  for (const caixa of caixas) caixa.checked = marcar;
  contar(formulario);
});
document.addEventListener('htmx:afterSwap', contarTodos); // a lista de mesas de outra data
addEventListener('pageshow', contarTodos); // também ao voltar: o navegador lembra o que estava marcado
contarTodos();
