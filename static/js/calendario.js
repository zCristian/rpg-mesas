/*
 * O calendário dos campos de dia (<c-campo ... calendario />), no lugar da lista
 * do aparelho. A lista (<select>) continua na página, escondida: é dela que vêm
 * os dias, é ela que vai no envio, e sem JavaScript é ela que aparece.
 *
 * Dia que não está na lista não dá para escolher (já passou, ou é longe demais).
 * Opção desativada é um dia em que a loja não abre: aparece riscado. Quem desativa
 * é o static/js/horarios.js, que por isso a página carrega antes deste.
 */
const UM_DIA = 24 * 60 * 60 * 1000;
const SETAS = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
const nomeDoMes = new Intl.DateTimeFormat('pt-BR', { month: 'long', year: 'numeric', timeZone: 'UTC' });

/* As contas são em UTC, onde todo dia tem 24 horas: "2027-01-15" ↔ Date. */
const emData = (iso) => new Date(`${iso}T00:00:00Z`);
const emTexto = (data) => data.toISOString().slice(0, 10);
const somar = (iso, dias) => emTexto(new Date(emData(iso).getTime() + dias * UM_DIA));
const diaDaSemana = (iso) => emData(iso).getUTCDay(); // domingo = 0
const mudarDeMes = (mes, n) => emTexto(new Date(Date.UTC(Number(mes.slice(0, 4)), Number(mes.slice(5)) - 1 + n, 1))).slice(0, 7);

function montar(painel) {
  const campo = painel.closest('.campo');
  const lista = campo.querySelector('select');
  const [volta, avanca] = painel.querySelectorAll('[data-mes]');
  const titulo = painel.querySelector('.calendario-mes');
  const corpo = painel.querySelector('tbody');
  const nota = painel.querySelector('.calendario-nota');
  let foco; // o dia em que as setas do teclado estão

  const botao = document.createElement('button');
  botao.type = 'button';
  botao.id = `${lista.id}_botao`;
  botao.className = `${lista.className} calendario-campo`;
  botao.setAttribute('aria-haspopup', 'dialog');
  botao.setAttribute('aria-expanded', 'false');
  botao.setAttribute('aria-controls', painel.id);
  const rotulo = campo.querySelector('label');
  rotulo.id ||= `${lista.id}_rotulo`;
  rotulo.htmlFor = botao.id;
  botao.setAttribute('aria-labelledby', `${rotulo.id} ${botao.id}`); // "Dia Quinta, 24/12/2026"
  if (lista.hasAttribute('aria-describedby')) botao.setAttribute('aria-describedby', lista.getAttribute('aria-describedby'));
  lista.before(botao);
  lista.hidden = true;

  const opcao = (iso) => [...lista.options].find(({ value }) => value === iso);
  const primeiro = () => lista.options[0].value;
  const ultimo = () => lista.options[lista.options.length - 1].value;

  function desenhar(mes) {
    const inicio = `${mes}-01`;
    const proximo = `${mudarDeMes(mes, 1)}-01`;
    titulo.textContent = nomeDoMes.format(emData(inicio));
    volta.disabled = mes <= primeiro().slice(0, 7);
    avanca.disabled = mes >= ultimo().slice(0, 7);
    painel.dataset.mesAtual = mes;

    const semanas = [];
    let temFechado = false;
    for (let dia = somar(inicio, -diaDaSemana(inicio)); dia < proximo;) {
      const semana = document.createElement('tr');
      for (let n = 0; n < 7; n += 1, dia = somar(dia, 1)) {
        const celula = semana.insertCell();
        const dado = opcao(dia);
        // Os dias do mês vizinho completam a semana só quando dá para escolher.
        if (!dado && !dia.startsWith(mes)) continue;
        const peca = document.createElement('button');
        peca.type = 'button';
        peca.className = 'calendario-dia';
        peca.dataset.dia = dia;
        peca.textContent = Number(dia.slice(8));
        peca.tabIndex = dia === foco ? 0 : -1;
        if (!dado) {
          peca.disabled = true;
        } else {
          peca.setAttribute('aria-label', dado.textContent); // "Quinta, 24/12/2026 (fechada)"
          peca.setAttribute('aria-pressed', String(dado.selected));
          if (dado.textContent.startsWith('Hoje')) peca.setAttribute('aria-current', 'date');
          if (dado.disabled) {
            peca.setAttribute('aria-disabled', 'true'); // as setas passam por ele, e o leitor de tela diz por quê
            temFechado = true;
          }
        }
        celula.append(peca);
      }
      semanas.push(semana);
    }
    corpo.replaceChildren(...semanas);
    nota.hidden = !temFechado;
  }

  function focar(iso) {
    foco = iso < primeiro() ? primeiro() : iso > ultimo() ? ultimo() : iso;
    desenhar(foco.slice(0, 7));
    corpo.querySelector(`[data-dia="${foco}"]`).focus({ preventScroll: true });
  }

  function trocarDeMes(n) {
    const mes = mudarDeMes(painel.dataset.mesAtual, n);
    const dia = `${mes}-01`;
    foco = dia < primeiro() ? primeiro() : dia;
    desenhar(mes);
    painel.scrollIntoView({ block: 'nearest' }); // o mês novo pode ter uma semana a mais
  }

  function atualizar() {
    botao.textContent = lista.selectedOptions[0]?.textContent ?? 'Escolha o dia';
    if (!painel.hidden) desenhar(painel.dataset.mesAtual);
  }

  function abrir() {
    painel.hidden = false;
    botao.setAttribute('aria-expanded', 'true');
    focar(lista.value || primeiro());
    painel.scrollIntoView({ block: 'nearest' });
  }

  function fechar(devolverFoco) {
    painel.hidden = true;
    botao.setAttribute('aria-expanded', 'false');
    if (devolverFoco) botao.focus({ preventScroll: true });
  }

  botao.addEventListener('click', () => (painel.hidden ? abrir() : fechar(true)));
  volta.addEventListener('click', () => trocarDeMes(-1));
  avanca.addEventListener('click', () => trocarDeMes(1));

  corpo.addEventListener('click', ({ target }) => {
    const peca = target.closest('[data-dia]');
    if (!peca || peca.disabled || peca.getAttribute('aria-disabled')) return;
    const mudou = lista.value !== peca.dataset.dia;
    lista.value = peca.dataset.dia;
    fechar(true);
    if (mudou) lista.dispatchEvent(new Event('change', { bubbles: true })); // as horas do dia e a estimativa
  });

  corpo.addEventListener('keydown', (evento) => {
    const { key } = evento;
    let destino;
    if (key in SETAS) destino = somar(foco, SETAS[key]);
    else if (key === 'Home') destino = somar(foco, -diaDaSemana(foco));
    else if (key === 'End') destino = somar(foco, 6 - diaDaSemana(foco));
    else if (key === 'PageUp') destino = somar(foco, -28);
    else if (key === 'PageDown') destino = somar(foco, 28);
    else return;
    evento.preventDefault();
    focar(destino);
  });

  campo.addEventListener('keydown', (evento) => {
    if (evento.key !== 'Escape' || painel.hidden) return;
    evento.preventDefault();
    fechar(true);
  });
  // Fecha ao tocar fora ou ao sair com o Tab.
  document.addEventListener('pointerdown', ({ target }) => {
    if (!painel.hidden && !painel.contains(target) && !botao.contains(target) && !rotulo.contains(target)) fechar(false);
  });
  painel.addEventListener('focusout', ({ relatedTarget }) => {
    if (relatedTarget && !painel.contains(relatedTarget) && relatedTarget !== botao) fechar(false);
  });

  // Outra loja muda os dias abertos: o horarios.js mexe na lista antes, na captura.
  document.addEventListener('change', atualizar);
  window.addEventListener('pageshow', atualizar); // o navegador devolve a escolha ao voltar para a página
  atualizar();
}

document.querySelectorAll('[data-calendario]').forEach(montar);
