/*
 * Criar mesa: só deixa escolher os dias e as horas em que a loja abre.
 * As opções vêm em #abertas: { loja: { "2027-01-15": [[840, 1320]] } }, em minutos
 * do dia; dia sem nada é fechado, e loja que não está ali não tem limite.
 * Se a mesa cabe até a loja fechar, quem diz é a estimativa, no site.
 */
const abertas = JSON.parse(document.getElementById('abertas').textContent);
const loja = document.getElementById('id_loja');
const dia = document.getElementById('id_dia');
const horario = document.getElementById('id_horario');

function limitar() {
  const dias = abertas[loja.value];
  for (const opcao of dia.options) {
    opcao.dataset.nome ??= opcao.textContent;
    opcao.disabled = Boolean(dias) && !dias[opcao.value]?.length;
    opcao.textContent = opcao.dataset.nome + (opcao.disabled ? ' (fechada)' : '');
  }
  escolherAberta(dia);

  const aberturas = dias?.[dia.value];
  for (const opcao of horario.options) {
    const [horas, minutos] = opcao.value.split(':').map(Number);
    const inicio = horas * 60 + minutos;
    opcao.disabled = Boolean(aberturas) && !aberturas.some(([abre, fecha]) => abre <= inicio && inicio < fecha);
    opcao.hidden = opcao.disabled;
  }
  escolherAberta(horario);
}

/* A escolhida não vale mais: fica a mais perto que vale. */
function escolherAberta(campo) {
  const { options, selectedIndex } = campo;
  if (!options[selectedIndex]?.disabled) return;
  const valem = [...options].filter((opcao) => !opcao.disabled);
  valem.sort((a, b) => Math.abs(a.index - selectedIndex) - Math.abs(b.index - selectedIndex));
  if (valem.length) campo.value = valem[0].value;
}

/* Na captura: antes de o HTMX ler o formulário para a estimativa. */
document.addEventListener('change', ({ target }) => {
  if (target === loja || target === dia) limitar();
}, true);
limitar();
