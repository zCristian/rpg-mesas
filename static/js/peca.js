/*
 * A tela "Sua peça" (/perfil/peca/): as abas, e o que muda junto com a escolha.
 * A peça grande vem do servidor (o hx-get da prévia), e as bordas copiam o padrão
 * dela. Sem JavaScript, as escolhas ficam todas à vista, e a peça muda depois de salvar.
 */
const formulario = document.querySelector('.peca-form');
const abas = formulario.querySelector('.peca-abas');
const partes = [...formulario.querySelectorAll('.peca-parte')];
const bordas = formulario.querySelector('.escolher-moldura');

function abrir(aba) {
  for (const botao of abas.children) {
    const aberta = botao === aba;
    botao.classList.toggle('ativo', aberta);
    botao.setAttribute('aria-pressed', aberta);
  }
  partes.forEach((parte, n) => { parte.hidden = abas.children[n] !== aba; });
}

function opcao(nome, valor) {
  return formulario.querySelector(`input[name="${nome}"][value="${valor}"]`);
}

function marcada(nome) {
  return formulario.querySelector(`input[name="${nome}"]:checked`);
}

const temaMarcado = () => formulario.querySelector('.escolher-tema :checked');

// A última cor e o último padrão simples, para voltar de um temático.
let cor = marcada('cor')?.value ?? formulario.dataset.cor;
let padrao = '';

/* Ou a cor com um padrão simples, ou um temático: marcar um desmarca o outro. */
function combinar(tocado) {
  if (tocado?.name === 'cor' && temaMarcado()) opcao('padrao', padrao).checked = true;
  const tema = temaMarcado();
  if (tema) {
    if (marcada('cor')) marcada('cor').checked = false;
    if (marcada('moldura')?.value === 'linha') opcao('moldura', '').checked = true;
  } else {
    if (!marcada('cor')) opcao('cor', cor).checked = true;
    cor = marcada('cor').value;
    padrao = marcada('padrao')?.value ?? '';
  }
  // Os padrões e as bordas usam a cor marcada, herdada do formulário; no temático, as bordas usam a dele.
  formulario.className = `peca-form peca-cor-${cor}`;
  bordas.classList.toggle('peca-com-tema', Boolean(tema));
  bordas.style.cssText = tema ? tema.parentElement.querySelector('.assento-peca').style.cssText : '';
}

abas.hidden = false;
abas.addEventListener('click', (evento) => {
  const botao = evento.target.closest('button');
  if (botao) abrir(botao);
});
abrir(abas.querySelector('[data-aberta]') ?? abas.children[0]);

// Antes da prévia, que escuta o mesmo toque e manda o que estiver marcado.
formulario.addEventListener('change', (evento) => combinar(evento.target), true);

// Ao voltar para a página, o navegador mantém o que estava marcado e não salvou.
addEventListener('pageshow', () => {
  combinar();
  htmx.trigger('#previa', 'atualizar');
});
