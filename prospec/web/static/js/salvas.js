// Aba Buscas salvas: lista com o resumo de cada busca (nº de processos, mudanças, obra, data da foto)
// e as ações abrir, renomear e excluir. Criar uma busca é pelo botão "Salvar busca" da Pesquisa ou do Mapa.
import { $, el, api, fmtInt, fmtData, fmtDiaMes, hojeIso, mostrarAviso } from './comum.js';
import { estado, ouvir, emitir, definirCriterios, mostrarAba, resumoFiltros } from './estado.js';
import { carregarBuscas, abrirBusca } from './pesquisa.js';

const AVISOS = 'salvas-avisos';
const st = { editando: null, excluindo: null, ocupado: null, rascunho: null };  // id da busca em cada estado; nome em edição

function plural(n, um, varios) { return `${fmtInt(n)} ${n === 1 ? um : varios}`; }

function tagsMudancas(b) {
  const c = b.contagens || {};
  return [
    [c.novos, plural(c.novos, 'novo', 'novos'), 'new'],
    [c.fase_mudou, plural(c.fase_mudou, 'mudou de fase', 'mudaram de fase'), 'y'],
    [c.venceram, plural(c.venceram, 'venceu', 'venceram'), 'r'],
    [c.nova_dou, plural(c.nova_dou, 'nova publicação D.O.U.', 'novas publicações D.O.U.'), 'new'],
    [c.sairam, plural(c.sairam, 'saiu do resultado', 'saíram do resultado'), 's'],
  ].filter(([n]) => n > 0).map(([, txt, cls]) => el('span', { class: `tag ${cls}` }, txt));
}

/** "hoje", "ontem" ou "em dd/mm/aaaa". */
function quando(iso) {
  if (iso === hojeIso()) return 'hoje';
  const ontem = new Date(); ontem.setDate(ontem.getDate() - 1);
  if (iso === hojeIso(ontem)) return 'ontem';
  return `em ${fmtData(iso)}`;
}

function linhaMudancas(b) {
  if (!b.data_foto) return [el('span', { class: 'note' }, 'ainda sem foto: ela é tirada quando a base da ANM estiver disponível')];
  if (!b.data_anterior) return [el('span', { class: 'note' }, 'primeira foto; as mudanças aparecem a partir da próxima atualização')];
  const tags = tagsMudancas(b);
  return [
    el('span', { class: 'note' }, `de ${fmtDiaMes(b.data_anterior)} a ${fmtDiaMes(b.data_foto)}:`),
    ...(tags.length ? tags : [el('span', { class: 'note' }, 'sem mudanças')]),
  ];
}

function linhaObra(b) {
  const partes = [];
  if (b.obra) {
    const raio = `raio ${String(b.obra.raio_km).replace('.', ',')} km`;
    const f = (n) => Number(n).toFixed(5).replace('.', ',');
    partes.push(`Obra: ${b.obra.nome || `${f(b.obra.lat)}; ${f(b.obra.lon)}`} (${raio})`);
  } else {
    partes.push('Sem obra (todo o Brasil)');
  }
  if (b.data_foto) partes.push(`atualizada ${quando(b.data_foto)}`);
  const base = (estado.status?.ultima_ok || '').slice(0, 10);
  if (b.data_foto && base && b.data_foto < base) partes.push(`a foto da base de ${fmtData(base)} ainda não foi tirada`);
  return partes.join(' · ');
}

// ------------------------------------------------------------------ ações
async function abrir(b, aba = 'pesquisa') {
  await abrirBusca(b.id);
  if (estado.busca?.id === b.id) mostrarAba(aba);
  else mostrarAviso('erro', 'Não foi possível abrir a busca salva. Veja a mensagem na aba Pesquisa.', 8000, AVISOS);
}

async function renomear(b, novo, msg) {
  const nome = novo.trim();
  if (!nome) { msg.textContent = 'Dê um nome à busca.'; msg.classList.remove('hidden'); return; }
  if (nome === b.nome) { st.editando = null; desenhar(); return; }
  st.ocupado = b.id;
  desenhar();
  try {
    // o PUT leva a busca inteira: lê os critérios gravados e troca só o nome (as fotos ficam)
    const atual = await api.get(`/api/buscas/${b.id}`);
    const r = await api.put(`/api/buscas/${b.id}`, { nome, filtros: atual.filtros, obra: atual.obra });
    st.editando = null;
    if (estado.busca?.id === b.id) { estado.busca.nome = nome; emitir('busca-renomeada', estado.busca); }
    mostrarAviso('info', `Busca renomeada para “${nome}”.`, 5000, AVISOS);
    if (r.aviso) mostrarAviso('erro', r.aviso, 0, AVISOS);
  } catch (e) {
    st.editando = null;
    mostrarAviso('erro', `Não foi possível renomear “${b.nome}”: ${e.message}`, 0, AVISOS);
  }
  st.ocupado = null;
  await carregarBuscas();
}

async function excluir(b) {
  st.ocupado = b.id;
  desenhar();
  try {
    await api.del(`/api/buscas/${b.id}`);
    st.excluindo = null;
    if (estado.busca?.id === b.id) definirCriterios({});  // a Pesquisa sai da busca excluída e mantém os filtros
    mostrarAviso('info', `Busca “${b.nome}” excluída.`, 5000, AVISOS);
  } catch (e) {
    mostrarAviso('erro', `Não foi possível excluir: ${e.message}`, 0, AVISOS);
  }
  st.ocupado = null;
  await carregarBuscas();
}

// ------------------------------------------------------------------ desenho
function formRenomear(b) {
  // a lista pode ser redesenhada enquanto se digita (lista recarregada): o texto digitado é mantido
  const continuar = st.rascunho !== null;
  if (!continuar) st.rascunho = b.nome || '';
  const entrada = el('input', { type: 'text', maxlength: '200', value: st.rascunho, 'aria-label': 'Novo nome da busca',
    oninput: (ev) => { st.rascunho = ev.target.value; } });
  const msg = el('div', { class: 'erro-campo hidden' });
  const cancelar = () => { st.editando = null; desenhar(); };
  entrada.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter') renomear(b, entrada.value, msg);
    if (ev.key === 'Escape') cancelar();
  });
  setTimeout(() => { entrada.focus(); if (!continuar) entrada.select(); }, 0);
  return el('div', { class: 'salva-form' }, entrada,
    el('button', { class: 'btn mini', onclick: () => renomear(b, entrada.value, msg) }, 'Salvar nome'),
    el('button', { class: 'btn alt mini', onclick: cancelar }, 'Cancelar'), msg);
}

function confirmarExclusao(b) {
  return el('div', { class: 'salva-confirma', role: 'alertdialog' },
    el('span', {}, 'Excluir a busca ', el('b', {}, `“${b.nome}”`),
      '? O histórico de mudanças dela também é apagado, e isso não pode ser desfeito.'),
    el('button', { class: 'btn perigo mini', onclick: () => excluir(b) }, 'Excluir'),
    el('button', { class: 'btn alt mini', onclick: () => { st.excluindo = null; desenhar(); } }, 'Cancelar'));
}

function item(b) {
  const ocupado = st.ocupado === b.id;
  const aberta = estado.busca?.id === b.id;
  const nome = b.nome ?? `Busca ${b.id}`;
  const topo = st.editando === b.id ? formRenomear(b) : el('div', { class: 'salva-topo' },
    el('b', { class: 'salva-nome' }, nome),
    b.erro ? null : el('span', {}, ' · ', b.n_processos === null || b.n_processos === undefined
      ? 'nº de processos ainda desconhecido'
      : plural(b.n_processos, 'processo', 'processos')),
    aberta ? el('span', { class: 'tag s' }, 'aberta na Pesquisa') : null);
  const acoes = el('div', { class: 'salva-acoes' },
    b.erro ? null : el('button', { class: 'btn mini', disabled: ocupado, onclick: () => abrir(b) }, 'Abrir'),
    !b.erro && b.obra ? el('button', { class: 'btn alt mini', disabled: ocupado, onclick: () => abrir(b, 'mapa') }, 'Ver no mapa') : null,
    b.erro ? null : el('button', { class: 'btn alt mini', disabled: ocupado || st.editando === b.id,
      onclick: () => { st.editando = b.id; st.rascunho = null; st.excluindo = null; desenhar(); } }, 'Renomear'),
    el('button', { class: 'btn alt mini', disabled: ocupado || st.excluindo === b.id,
      onclick: () => { st.excluindo = b.id; st.editando = null; desenhar(); } }, 'Excluir'),
    ocupado ? el('span', { class: 'girando' }) : null);
  const corpo = b.erro
    ? [el('div', { class: 'aviso erro', style: 'margin:6px 0 0' }, `Esta busca não pôde ser lida: ${b.erro}`)]
    : [
      el('div', { class: 'salva-mudancas' }, linhaMudancas(b)),
      el('div', { class: 'chips-resumo' }, resumoFiltros(b.filtros).map((t) => el('span', { class: 'chip-resumo' }, t))),
      el('div', { class: 'note' }, linhaObra(b)),
    ];
  return el('div', { class: `salva${aberta ? ' aberta' : ''}`, dataset: { id: String(b.id) } },
    el('div', { class: 'salva-cab' }, topo, acoes),
    ...corpo,
    st.excluindo === b.id ? confirmarExclusao(b) : null);
}

function desenhar() {
  const h = estado.status?.horario_atualizacao;
  $('salvas-titulo').textContent = `Buscas salvas${h ? ` · atualizadas todo dia às ${h}` : ''}`;
  // leitura que falhou: mostra o erro e mantém a última lista lida (o "nenhuma busca" só vale após ler com sucesso)
  $('salvas-erro').replaceChildren(...(estado.erroBuscas ? [el('div', { class: 'aviso erro', role: 'alert' },
    el('span', {}, estado.buscasCarregadas
      ? `Não foi possível atualizar a lista de buscas salvas: ${estado.erroBuscas} A lista abaixo é a última lida.`
      : `Não foi possível ler as buscas salvas: ${estado.erroBuscas}`),
    el('button', { class: 'link', onclick: () => carregarBuscas() }, 'tentar de novo'))] : []));
  const lista = $('salvas-lista');
  if (!estado.buscas.length) {
    if (estado.buscasCarregadas) {
      lista.replaceChildren(el('div', { class: 'vazio' },
        'Nenhuma busca salva ainda. Monte os filtros na Pesquisa (ou a obra no Mapa) e clique em “Salvar busca”.'));
    } else {
      lista.replaceChildren(estado.erroBuscas ? '' : el('div', { class: 'note' }, 'Carregando…'));
    }
    return;
  }
  // ids que sumiram da lista não ficam presos em edição/exclusão
  const ids = new Set(estado.buscas.map((b) => b.id));
  if (!ids.has(st.editando)) st.editando = null;
  if (!ids.has(st.excluindo)) st.excluindo = null;
  if (st.editando === null) st.rascunho = null;
  lista.replaceChildren(...estado.buscas.map(item));
}

export function iniciarSalvas() {
  $('salvas-recarregar').addEventListener('click', () => carregarBuscas());
  // redesenhar no meio de uma renomeação apagaria o que está sendo digitado
  const redesenhar = () => { if (st.editando === null) desenhar(); };
  ouvir('buscas', desenhar);
  ouvir('status', redesenhar);
  ouvir('criterios', redesenhar);   // marca "aberta na Pesquisa"
  ouvir('aba', (aba) => { if (aba === 'salvas') carregarBuscas(); });
  desenhar();
}
