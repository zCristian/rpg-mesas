/*
 * A tela "Sua peça" (/perfil/peca/): as abas, e o que muda junto com a escolha.
 * A peça grande vem do servidor (o hx-get da prévia). Sem JavaScript, as
 * escolhas ficam todas à vista, e a peça muda depois de salvar.
 */
const formulario = document.querySelector('.peca-form');
const abas = formulario.querySelector('.peca-abas');
const partes = [...formulario.querySelectorAll('.escolher-peca')];

function abrir(aba) {
  for (const botao of abas.children) {
    const aberta = botao === aba;
    botao.classList.toggle('ativo', aberta);
    botao.setAttribute('aria-pressed', aberta);
  }
  partes.forEach((parte, n) => { parte.hidden = abas.children[n] !== aba; });
}

function marcada(nome) {
  return formulario.querySelector(`input[name="${nome}"]:checked`);
}

/* As bordas usam a cor marcada: ela é herdada do formulário. */
function pintar() {
  formulario.className = `peca-form peca-cor-${marcada('cor').value}`;
}

abas.hidden = false;
abas.addEventListener('click', (evento) => {
  const botao = evento.target.closest('button');
  if (botao) abrir(botao);
});
abrir(abas.children[0]);

formulario.addEventListener('change', pintar);

// Ao voltar para a página, o navegador mantém o que estava marcado e não salvou.
addEventListener('pageshow', () => {
  pintar();
  htmx.trigger('#previa', 'atualizar');
});
