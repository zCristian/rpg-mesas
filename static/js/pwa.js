/*
 * O site como aplicativo no celular (config/pwa.py): liga o service worker, que
 * mostra a tela "Você está sem internet", e cuida do botão "Adicionar à tela
 * inicial" (templates/cotton/instalar.html).
 */

if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js');
}

/* O Chrome do Android avisa que dá para instalar com este evento. O
   preventDefault cala a faixa que ele mostraria sozinho (nada pula na tela,
   decisão de 2026-12-23), e o evento guardado abre a pergunta quando a pessoa
   toca no botão. O Chrome do computador também avisa, mas o botão é só do celular. */
let convite = null;

addEventListener('beforeinstallprompt', (evento) => {
  evento.preventDefault();
  if (matchMedia('(pointer: coarse)').matches) {
    convite = evento;
    mostrarInstalar(true);
  }
});

addEventListener('appinstalled', () => mostrarInstalar(false));

function mostrarInstalar(mostrar) {
  const instalar = document.querySelector('[data-instalar]');
  if (instalar) instalar.hidden = !mostrar;
}

/* O iPhone e o Firefox do Android não têm esse evento: neles, o botão mostra os
   passos do menu de cada um. O iPad se apresenta
   como Mac, mas com tela de toque. Sem "Safari/", é o navegador de dentro de
   outro aplicativo (o Instagram, por exemplo), que não instala. */
const noIphone = (/iPhone|iPad|iPod/.test(navigator.userAgent)
    || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1))
  && /Safari\//.test(navigator.userAgent);
const noFirefoxAndroid = /Android.*Firefox\//.test(navigator.userAgent);
const jaInstalado = navigator.standalone || matchMedia('(display-mode: standalone)').matches;

if ((noIphone || noFirefoxAndroid) && !jaInstalado) mostrarInstalar(true);

document.querySelector('[data-instalar] button')?.addEventListener('click', async (evento) => {
  if (convite) {
    const pergunta = convite;
    convite = null; // cada convite vale uma vez; se a pessoa recusar, o Chrome pode mandar outro
    pergunta.prompt();
    await pergunta.userChoice;
    mostrarInstalar(convite !== null);
  } else {
    const botao = evento.currentTarget;
    const passos = document.querySelector(`[data-passos="${noFirefoxAndroid ? 'firefox' : 'iphone'}"]`);
    passos.hidden = !passos.hidden;
    botao.setAttribute('aria-expanded', String(!passos.hidden));
    if (!passos.hidden) passos.scrollIntoView({ block: 'nearest' });
  }
});
