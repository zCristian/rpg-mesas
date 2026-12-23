/*
 * O site como aplicativo no celular (config/pwa.py): liga o service worker, que
 * mostra a tela "Você está sem internet".
 */

if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js');
}

/* Sem convite pulando na tela: quem quiser instala pelo menu do navegador
   (decisão de 2026-12-23). Isto só cala a faixa que o Chrome do Android mostra. */
addEventListener('beforeinstallprompt', (evento) => evento.preventDefault());
