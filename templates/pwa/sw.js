// Service worker: um script do site que o navegador deixa rodando entre as
// páginas e a rede. Este só faz uma coisa: se a página não abre por falta de
// internet, mostra a nossa tela no lugar da do navegador. Não guarda páginas nem
// dados: uma agenda guardada mostraria vaga que já foi ocupada (2026-12-23).
// Servido por config/pwa.py.

const SEM_INTERNET = '{{ pagina|escapejs }}';

// A versão nova vale já, sem esperar a pessoa fechar todas as abas do site.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (evento) => evento.waitUntil(self.clients.claim()));

self.addEventListener('fetch', (evento) => {
  const pedido = evento.request;
  // Só páginas: imagens, CSS, HTMX e envio de formulário seguem direto para a rede.
  if (pedido.mode !== 'navigate' || pedido.method !== 'GET') return;
  evento.respondWith(
    fetch(pedido).catch(() => new Response(SEM_INTERNET, {
      status: 503,
      headers: { 'Content-Type': 'text/html; charset=utf-8' },
    })),
  );
});
