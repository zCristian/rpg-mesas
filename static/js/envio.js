/*
 * O que a pessoa vê entre tocar num botão e a resposta chegar:
 * - demorou mais de meio segundo: o botão diz "Enviando…";
 * - não teve resposta: a faixa vermelha no pé da tela (templates/cotton/falha.html).
 * Vale para os botões do HTMX e para os formulários comuns.
 */

const falhas = document.querySelector('[data-falha]').children;
const enviando = new Map(); // formulário → o que devolve o botão ao normal

function mostrarFalha(tipo) { // sem tipo: esconde a faixa
  for (const falha of falhas) falha.hidden = falha.dataset.tipo !== tipo;
}

function comecar(formulario) {
  const botao = formulario.querySelector('button:not([type="button"])'); // o de enviar
  const conteudo = [...botao.childNodes];
  const demora = setTimeout(() => botao.replaceChildren('Enviando…'), 500);
  enviando.set(formulario, () => { // devolve o dado, o ícone e o texto que estavam lá
    clearTimeout(demora);
    botao.replaceChildren(...conteudo);
  });
}

function terminar(formulario) {
  enviando.get(formulario)?.();
  enviando.delete(formulario);
}

/* HTMX. A tela do QR pergunta sozinha a cada 5 s: ela não esconde a faixa ao
   perguntar (piscaria), só quando a resposta chega. */
document.addEventListener('htmx:beforeRequest', ({ detail }) => {
  if (!detail.elt.matches('[hx-trigger^="every"]')) mostrarFalha();
  if (detail.elt.matches('form[hx-post]')) comecar(detail.elt);
});
document.addEventListener('htmx:afterRequest', ({ detail }) => {
  const { elt } = detail.requestConfig;
  if (elt.matches('form[hx-post]')) terminar(elt); // a estimativa de criar mesa não solta o botão de um envio
  if (detail.successful) mostrarFalha();
});
document.addEventListener('htmx:sendError', () => mostrarFalha('rede'));
/* 403: o login mudou em outra aba, e o código de segurança desta página venceu.
   404: a mesa foi apagada com a página aberta. Atualizar resolve ou explica os dois. */
document.addEventListener('htmx:responseError', ({ detail }) => {
  mostrarFalha([403, 404].includes(detail.xhr.status) ? 'pagina' : 'site');
});

/* Formulário comum (criar mesa, perfil, entrar no site): sem internet, o navegador
   sairia da página, e o que foi escrito se perderia. Então primeiro confere se o
   site responde, e só depois envia. Vale também para o Wi-Fi ligado sem internet,
   que o navigator.onLine não percebe. */
const conferidos = new WeakSet();

document.addEventListener('submit', async (evento) => {
  const formulario = evento.target;
  if (formulario.method !== 'post' || formulario.hasAttribute('hx-post') || !formulario.requestSubmit) return;
  if (conferidos.delete(formulario)) return; // a segunda passada: segue para o site
  evento.preventDefault();
  if (enviando.has(formulario)) return; // toque repetido
  mostrarFalha();
  comecar(formulario);
  try {
    await fetch('/sw.js', { method: 'HEAD', cache: 'no-store' }); // a resposta mais leve do site
  } catch {
    terminar(formulario);
    mostrarFalha('rede');
    return;
  }
  conferidos.add(formulario);
  formulario.requestSubmit(evento.submitter);
});

/* Voltou para esta página pelo "voltar" do celular: o botão não pode continuar em "Enviando…". */
addEventListener('pageshow', (evento) => {
  if (evento.persisted) [...enviando.keys()].forEach(terminar);
});
