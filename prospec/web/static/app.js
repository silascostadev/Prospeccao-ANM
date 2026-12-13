// Prospecção ANM — ponto de entrada da página (módulos ES, sem etapa de build).
//   js/estado.js   estado compartilhado entre as abas (filtros, obra, busca salva) e eventos
//   js/comum.js    DOM seguro, formatação pt-BR, API, avisos
//   js/filtros.js  barra de filtros      js/pesquisa.js  aba Pesquisa
//   js/detalhes.js painel do processo    js/exportar.js  Excel/KMZ
//   js/mapa.js     aba Mapa / Raio da obra (Leaflet carregado só quando a aba abre)
//   js/salvas.js   aba Buscas salvas    js/configuracoes.js  horário, "Atualizar agora", grupos
import { $, el, api, fmtData, fmtHora, hojeIso, diasEntre } from './js/comum.js';
import { estado, ouvir, emitir, mostrarAba } from './js/estado.js';
import { definirOpcoes } from './js/filtros.js';
import { iniciarPesquisa, carregarBuscas } from './js/pesquisa.js';
import { iniciarMapa } from './js/mapa.js';
import { iniciarSalvas } from './js/salvas.js';
import { iniciarConfiguracoes } from './js/configuracoes.js';

const ABAS = ['pesquisa', 'mapa', 'salvas', 'config'];
const POLL_ATUALIZANDO_MS = 5000;
const POLL_NORMAL_MS = 5 * 60 * 1000;

// ------------------------------------------------------------------ abas
function trocarAba(aba) {
  for (const a of ABAS) $(`aba-${a}`).classList.toggle('hidden', a !== aba);
  for (const link of document.querySelectorAll('#abas a')) link.classList.toggle('on', link.dataset.aba === aba);
  if (location.hash !== `#${aba}`) history.replaceState(null, '', `#${aba}`);
}

// ------------------------------------------------------------------ status da base
function textoProxima(iso) {
  if (!iso) return '';
  const dias = diasEntre(hojeIso(), iso.slice(0, 10));
  if (dias === 0) return `hoje ${fmtHora(iso)}`;
  if (dias === 1) return `amanhã ${fmtHora(iso)}`;
  return `${fmtData(iso)} às ${fmtHora(iso)}`;
}

function desenharStatus(s) {
  const partes = [s.ultima_ok
    ? `Base ANM atualizada em ${fmtData(s.ultima_ok)} às ${fmtHora(s.ultima_ok)}`
    : 'Base ANM ainda não baixada'];
  if (s.atualizando) partes.push('atualizando agora…');
  else if (s.proxima) partes.push(`próxima: ${textoProxima(s.proxima)}`);
  $('status-base').textContent = partes.join(' · ');
  $('status-base').title = (s.avisos || []).length ? `Avisos da última atualização:\n${s.avisos.join('\n')}` : '';

  const faixa = $('faixa-erro');
  if (s.erro) {
    const erro = /[.!?]$/.test(s.erro.trim()) ? s.erro.trim() : `${s.erro.trim()}.`;
    faixa.replaceChildren(el('b', {}, 'A última atualização da base ANM falhou:'), erro, ' ',
      s.ultima_ok
        ? `O app continua usando a base de ${fmtData(s.ultima_ok)} às ${fmtHora(s.ultima_ok)}.`
        : 'Ainda não há uma base da ANM para usar.');
    faixa.classList.remove('hidden');
  } else {
    faixa.classList.add('hidden');
    faixa.replaceChildren();
  }
}

let timerStatus = null;
async function verificarStatus() {
  clearTimeout(timerStatus);
  const anterior = estado.status;
  try {
    const s = await api.get('/api/status');
    estado.status = s;
    desenharStatus(s);
    emitir('status', s);
    const baseMudou = anterior && (anterior.ultima_ok !== s.ultima_ok || anterior.base_disponivel !== s.base_disponivel);
    if (baseMudou) {  // base nova: recarrega opções, buscas salvas e o resultado
      await carregarOpcoes();
      await carregarBuscas();
      emitir('base-nova', s);
    }
  } catch (e) {
    $('status-base').textContent = e.message;
  }
  const s = estado.status;
  timerStatus = setTimeout(verificarStatus, s && s.atualizando ? POLL_ATUALIZANDO_MS : POLL_NORMAL_MS);
}

// ------------------------------------------------------------------ opções dos filtros
async function carregarOpcoes() {
  try {
    estado.opcoes = await api.get('/api/opcoes');
  } catch (e) {
    estado.opcoes = null;
    console.warn('opções:', e.message);
  }
  definirOpcoes(estado.opcoes);
  emitir('opcoes', estado.opcoes);
  if (estado.opcoes) desenharAvisoNovos(estado.opcoes.substancias_novas_sem_grupo || []);
}

/** Selo na aba Configurações quando a base trouxe nomes novos de substância sem grupo (spec 3a). */
function desenharAvisoNovos(novos) {
  const b = $('aviso-novos');
  b.textContent = novos.length ? `⚠ ${novos.length}` : '';
  b.title = novos.length
    ? `${novos.length === 1 ? 'Um nome novo' : `${novos.length} nomes novos`} de substância na base da ANM sem grupo: ${novos.join(', ')}`
    : '';
  b.classList.toggle('hidden', !novos.length);
}

// ------------------------------------------------------------------ início
ouvir('aba', trocarAba);
for (const link of document.querySelectorAll('#abas a')) {
  link.addEventListener('click', (ev) => { ev.preventDefault(); mostrarAba(link.dataset.aba); });
}
window.addEventListener('hashchange', () => {  // link #aba digitado ou colado na barra de endereço
  const aba = location.hash.slice(1);
  if (ABAS.includes(aba) && aba !== estado.aba) mostrarAba(aba);
});
const inicial = location.hash.slice(1);
mostrarAba(ABAS.includes(inicial) ? inicial : 'pesquisa');

ouvir('novos-sem-grupo', desenharAvisoNovos);  // Configurações leu os grupos ou dispensou o aviso
ouvir('pedir-status', verificarStatus);     // Configurações: depois de salvar o horário ou pedir a atualização
// grupos novos nas sugestões do filtro; um grupo alterado muda o resultado das pesquisas que o usam
ouvir('grupos-salvos', async () => { await carregarOpcoes(); emitir('resultado-mudou'); });

iniciarPesquisa();
iniciarMapa();
iniciarSalvas();
iniciarConfiguracoes();
verificarStatus();
carregarOpcoes();
carregarBuscas();
