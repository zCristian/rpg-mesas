/*
 * Avisos automáticos (contas/avisos.py): ativa e desativa neste aparelho, e escolhe o que o
 * <c-avisos /> mostra. O navegador só pergunta se a pessoa permite depois do toque no botão:
 * nada pula na tela sozinho.
 */
const AGORA_NAO = 'avisos-agora-nao'; // neste aparelho; o perfil continua oferecendo
const marca = document.querySelector('meta[name="avisos"]');
const recebeAvisos = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;

const registroAtual = async () => (await navigator.serviceWorker.ready).pushManager.getSubscription();

async function mandar(endereco, dados) {
  const { 'X-CSRFToken': token } = JSON.parse(document.body.getAttribute('hx-headers'));
  const resposta = await fetch(endereco, {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token }, body: JSON.stringify(dados),
  });
  if (!resposta.ok) throw new Error(`O site respondeu ${resposta.status}`);
}

/* A chave do site, de base64 para os bytes que o navegador pede. */
const chaveDoSite = () => Uint8Array.from(
  atob(marca.content.replace(/-/g, '+').replace(/_/g, '/')), (letra) => letra.charCodeAt(0),
);

function mesmaChave(registro) {
  const usada = registro.options.applicationServerKey;
  return !usada || String(new Uint8Array(usada)) === String(chaveDoSite());
}

async function registrar() {
  const { pushManager } = await navigator.serviceWorker.ready;
  let registro = await pushManager.getSubscription();
  if (registro && !mesmaChave(registro)) { // o site trocou de chave: o registro antigo não recebe mais nada
    await registro.unsubscribe();
    registro = null;
  }
  registro ??= await pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: chaveDoSite() });
  await mandar(marca.dataset.ativar, registro);
  sessionStorage.setItem('avisos', marca.dataset.pessoa);
}

async function situacao() {
  if (!recebeAvisos) return typeof noIphone !== 'undefined' && noIphone && !jaInstalado ? 'iphone' : 'sem';
  if (Notification.permission === 'denied') return 'bloqueado';
  return Notification.permission === 'granted' && await registroAtual() ? 'ativo' : 'pedir';
}

/* Mostra só o pedaço da vez; sem um pedaço para ela, a caixa toda some. */
function mostrar(caixa, vez) {
  let achou = false;
  for (const pedaco of caixa.querySelectorAll('[data-quando]')) {
    pedaco.hidden = pedaco.dataset.quando !== vez;
    achou ||= !pedaco.hidden;
  }
  caixa.hidden = !achou;
}

async function arrumar(raiz) {
  const caixas = [...raiz.querySelectorAll('[data-avisos]')];
  if (!caixas.length) return;
  const vez = await situacao();
  for (const caixa of caixas) {
    const recusou = caixa.dataset.avisos === 'mesa' && localStorage.getItem(AGORA_NAO);
    mostrar(caixa, recusou ? '' : vez);
  }
}

document.addEventListener('click', async ({ target }) => {
  const botao = target.closest('[data-avisos-acao]');
  if (!botao) return;
  const caixa = botao.closest('[data-avisos]');
  const acao = botao.dataset.avisosAcao;
  if (acao === 'agora_nao') {
    localStorage.setItem(AGORA_NAO, '1');
    mostrar(caixa, '');
    return;
  }
  botao.disabled = true;
  try {
    if (acao === 'ativar') {
      const permissao = await Notification.requestPermission();
      if (permissao === 'granted') await registrar();
      mostrar(caixa, { granted: 'ativado', denied: 'bloqueado' }[permissao] ?? 'pedir');
    } else {
      const registro = await registroAtual();
      if (registro) {
        await mandar(marca.dataset.desativar, { endpoint: registro.endpoint });
        await registro.unsubscribe();
      }
      mostrar(caixa, 'pedir');
    }
  } catch (erro) {
    console.error(erro);
    mostrar(caixa, 'falhou');
  } finally {
    botao.disabled = false;
  }
});

/* Uma vez por visita, confirma o registro: o site pode ter perdido este aparelho, ou outra pessoa entrou nele. */
async function confirmarRegistro() {
  if (!recebeAvisos || Notification.permission !== 'granted') return;
  if (sessionStorage.getItem('avisos') === marca.dataset.pessoa) return;
  if (await registroAtual()) await registrar();
}

document.addEventListener('htmx:afterSwap', () => arrumar(document)); // entrar na mesa troca o miolo da página
arrumar(document);
confirmarRegistro().catch(console.error);
