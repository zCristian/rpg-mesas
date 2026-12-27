// Service worker: um script do site que o navegador deixa rodando entre as
// páginas e a rede. Este faz duas coisas: se a página não abre por falta de
// internet, mostra a nossa tela no lugar da do navegador; e mostra os avisos
// automáticos, mesmo com o site fechado (contas/avisos.py). Não guarda páginas nem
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

self.addEventListener('push', (evento) => {
  const { titulo, texto, url } = evento.data.json();
  evento.waitUntil(self.registration.showNotification(titulo, {
    body: texto, icon: '{{ icone|escapejs }}', lang: 'pt-BR', data: { url },
  }));
});

// O toque abre a mesa: numa janela do site que já esteja nela, ou numa nova.
self.addEventListener('notificationclick', (evento) => {
  evento.notification.close();
  const destino = new URL(evento.notification.data.url, self.location.origin).href;
  evento.waitUntil((async () => {
    const janelas = await self.clients.matchAll({ type: 'window' });
    const aberta = janelas.find((janela) => janela.url.split('#')[0] === destino);
    if (!aberta) return self.clients.openWindow(destino);
    await aberta.focus();
    return aberta.navigate(destino); // a página aberta ainda mostra a mesa como era
  })());
});
