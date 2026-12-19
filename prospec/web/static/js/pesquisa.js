// Aba Pesquisa: tabela de resultados, seleção, exportações, faixa de mudanças da busca salva.
import { $, el, api, fmtInt, fmtArea, fmtKm, fmtData, fmtDiaMes, fmtProcesso, tagSelo, hojeIso, diasEntre, mostrarAviso } from './comum.js';
import { estado, ouvir, emitir, definirCriterios, mostrarAba, definirColunas, CHAVES_PADRAO } from './estado.js';
import { iniciarFiltros, lerFiltros, escreverFiltros, limparFiltros, mesmosFiltros } from './filtros.js';
import { abrirDetalhes, definirAcaoKmz } from './detalhes.js';
import { baixarExcel, baixarKmz, exportando } from './exportar.js';

const POR_PAGINA = [50, 100, 200, 500];

// estado desta aba
const st = {
  pagina: 1, porPagina: 100, ordem: null, soMudancas: false,
  resp: null, erro: null, carregando: false, seq: 0, pendente: false,
  sel: new Map(),     // processo -> true, na ordem em que foi marcado (sobrevive à paginação/ordenação)
  todos: false,       // "Selecionar todos (N)": exporta com processos: null
};

// ------------------------------------------------------------------ colunas (spec §2, nesta ordem)
const ROTULO_MUDANCA = {
  novo: ['novo', 'new'], fase_mudou: ['fase mudou', 'y'], venceu: ['venceu', 'r'],
  nova_dou: ['nova D.O.U.', 'new'], saiu: ['saiu do resultado', 's'],
};

function celVencimento(l) {
  const texto = l.vencimento_texto ?? (l.vencimento ? fmtData(l.vencimento) : '');
  if (l.vencimento && l.selo === 'Válido') {
    const dias = diasEntre(hojeIso(), l.vencimento);
    if (dias >= 0 && dias <= 90) {
      return [texto, el('span', { class: 'alerta-venc', title: 'Vence em até 90 dias' }, `⚠ ${dias === 0 ? 'hoje' : `${dias} dia${dias === 1 ? '' : 's'}`}`)];
    }
  }
  return texto;
}

const longo = (v) => el('span', { title: v || '' }, v || '');

const COLUNAS = [
  { titulo: 'Processo', ordem: 'processo', cel: (l) => celProcesso(l) },
  { titulo: 'Fase atual', ordem: 'fase', cel: (l) => l.fase || '' },
  { titulo: 'Validade', ordem: 'selo', cel: (l) => tagSelo(l.selo) },
  { titulo: 'Vencimento', ordem: 'vencimento', cel: celVencimento },
  { titulo: 'D.O.U.', ordem: 'dou_data', cel: (l) => (l.na_base === false ? '' : l.dou_data ? `Sim · ${fmtData(l.dou_data)}` : el('b', {}, 'Não')) },
  { titulo: 'Substância', ordem: 'substancias', classe: 'longo', cel: (l) => longo(l.substancias) },
  { titulo: 'Tipo de uso', ordem: 'usos', classe: 'longo', cel: (l) => longo(l.usos) },
  { titulo: 'Área (ha)', ordem: 'area_ha', classe: 'num', cel: (l) => fmtArea(l.area_ha) },
  { titulo: 'Titular', ordem: 'titular', classe: 'longo', cel: (l) => longo(l.titular) },
  { titulo: 'CPF/CNPJ', ordem: 'titular_doc', cel: (l) => l.titular_doc || '' },
  { titulo: 'Arrendatário (CPF/CNPJ)', ordem: 'arrendatario', classe: 'longo', cel: (l) => longo(l.arrendatario_texto) },
  { titulo: 'Município', ordem: 'municipios', classe: 'longo', cel: (l) => longo(l.municipios) },
  { titulo: 'UF', ordem: 'uf', cel: (l) => l.uf || '' },
  { titulo: 'Distância da obra', ordem: 'distancia_km', classe: 'num', soComObra: true, cel: (l) => fmtKm(l.distancia_km) },
];

function celProcesso(l) {
  const tags = (l.mudancas || []).map((m) => {
    const [txt, cls] = ROTULO_MUDANCA[m] || [m, 's'];
    return el('span', { class: `tag ${cls} mud` }, txt);
  });
  if (l.na_base === false) {
    return [fmtProcesso(l.processo), ...tags, el('span', { class: 'tag s mud', title: 'O processo não está mais na base da ANM.' }, 'fora da base ANM')];
  }
  return [el('button', { class: 'proc', title: 'Ver detalhes do processo', onclick: () => abrirDetalhes(l.processo) },
    fmtProcesso(l.processo)), ...tags];
}

// ------------------------------------------------------------------ pesquisa
function corpoPesquisa() {
  const corpo = { pagina: st.pagina, por_pagina: st.porPagina, ordem: st.ordem };
  if (estado.busca) {
    // regra: busca salva -> só busca_id (o servidor usa os filtros e a obra gravados)
    corpo.busca_id = estado.busca.id;
    corpo.so_mudancas = st.soMudancas;
  } else {
    corpo.filtros = estado.filtros;
    corpo.obra = estado.obra;
  }
  return corpo;
}

/**
 * Com a aba escondida (por exemplo, arrastando a obra no Mapa) a pesquisa fica pendente até a aba
 * voltar: evita uma consulta por movimento. A resposta que estiver a caminho é descartada.
 */
function pesquisarQuandoVisivel() {
  if (estado.aba === 'pesquisa') { pesquisar(); return; }
  st.seq++;
  st.pendente = true;
}

export async function pesquisar() {
  st.pendente = false;
  const meu = ++st.seq;
  st.carregando = true;
  $('tabela-wrap').classList.add('carregando');
  desenharContador();
  try {
    const resp = await api.post('/api/pesquisar', corpoPesquisa());
    if (meu !== st.seq) return;
    st.resp = resp;
    st.erro = null;
    const paginas = Math.max(1, Math.ceil(resp.total / st.porPagina));
    if (st.pagina > paginas) { st.pagina = paginas; pesquisar(); return; }
  } catch (e) {
    if (meu !== st.seq) return;
    st.resp = null;
    st.erro = e.message;
  }
  st.carregando = false;
  $('tabela-wrap').classList.remove('carregando');
  desenhar();
}

function limparSelecao() {
  st.sel.clear();
  st.todos = false;
}

// ------------------------------------------------------------------ desenho
function desenhar() {
  desenharBanner();
  desenharTabela();
  desenharContador();
  desenharPaginacao();
  $('b-colunas-padrao').classList.toggle('hidden', estado.colunas.join() === CHAVES_PADRAO.join());
}

function desenharContador() {
  const r = st.resp;
  const c = $('contador');
  const nSel = st.todos ? (r?.total_resultado ?? 0) : st.sel.size;
  if (!r) {
    c.replaceChildren(st.carregando ? 'Pesquisando…' : '—');
  } else {
    const partes = st.soMudancas
      ? [el('b', {}, fmtInt(r.total)), ` mudança${r.total === 1 ? '' : 's'} (de ${fmtInt(r.total_resultado)} processos)`]
      : [el('b', {}, fmtInt(r.total)), ` processo${r.total === 1 ? '' : 's'}`];
    c.replaceChildren(...partes, ' · ', el('span', {}, `${fmtInt(nSel)} selecionado${nSel === 1 ? '' : 's'}`),
      st.todos ? ' (todos os resultados)' : '',
      ...(nSel ? [' ', el('button', { class: 'link', onclick: () => { limparSelecao(); desenhar(); } }, 'limpar')] : []),
      st.carregando ? ' · pesquisando…' : '');
  }
  const bTodos = $('b-todos');
  bTodos.disabled = !r || (!st.todos && !r.total_resultado);
  bTodos.textContent = st.todos ? '✕ Limpar seleção' : `☑ Selecionar todos${r ? ` (${fmtInt(r.total_resultado)})` : ''}`;
  bTodos.title = st.todos ? '' : 'Marca todos os resultados da busca, inclusive os que não estão nesta página';
  const ocupado = exportando();
  $('b-excel').disabled = !r || ocupado || (!r.total_resultado && !nSel);
  $('b-excel').title = nSel ? `Exporta os ${fmtInt(nSel)} selecionados` : 'Sem seleção: exporta todos os resultados';
  $('b-kmz').disabled = !r || ocupado;
}

/**
 * A linha aparece marcada? No modo "todos" a exportação leva só o resultado atual (processos: null),
 * então quem saiu do resultado (no_resultado false, em "só as mudanças") não aparece marcado.
 */
function estaMarcada(l) {
  if (l.na_base === false) return false;
  if (st.todos) return l.no_resultado !== false;
  return st.sel.has(l.processo);
}

function cabecalho(colunas, linhas) {
  // linhas que a caixa do cabeçalho considera (no modo "todos", sem as que saíram do resultado)
  const consideradas = linhas.filter((l) => l.na_base !== false && !(st.todos && l.no_resultado === false));
  const linhasSelecionaveis = consideradas.map((l) => l.processo);
  const marcadas = consideradas.filter(estaMarcada).length;
  const caixa = el('input', {
    type: 'checkbox', title: 'Marcar as linhas desta página', 'aria-label': 'Marcar as linhas desta página',
    checked: linhasSelecionaveis.length > 0 && marcadas === linhasSelecionaveis.length,
    disabled: st.todos || !linhasSelecionaveis.length,
    onchange: (ev) => {
      for (const p of linhasSelecionaveis) { if (ev.target.checked) st.sel.set(p, true); else st.sel.delete(p); }
      desenhar();
    },
  });
  caixa.indeterminate = marcadas > 0 && marcadas < linhasSelecionaveis.length;
  return el('tr', {}, el('th', {}, caixa), colunas.map((c) => {
    const ativa = st.ordem?.coluna === c.ordem;
    const th = el('th', {
      class: `ord ${c.classe === 'num' ? 'num' : ''}`, title: 'Clique para ordenar; arraste para mudar a coluna de lugar',
      draggable: 'true',
      onclick: () => {
        st.ordem = ativa ? { coluna: c.ordem, desc: !st.ordem.desc } : { coluna: c.ordem, desc: false };
        st.pagina = 1;
        pesquisar();
      },
    }, c.titulo, ativa ? el('span', { class: 'seta' }, st.ordem.desc ? '▼' : '▲') : null);
    tornarArrastavel(th, c.ordem);
    return th;
  }), el('th', {}, ''));
}

// ------------------------------------------------------------------ arrastar colunas
let arrastada = null;  // chave da coluna sendo arrastada

function limparMarcas() {
  for (const th of $('tabela').tHead.querySelectorAll('th')) th.classList.remove('arrastando', 'solta-antes', 'solta-depois');
}

/** Metade esquerda do cabeçalho = a coluna cai antes dele; metade direita = depois. */
function caiDepois(th, ev) {
  const r = th.getBoundingClientRect();
  return ev.clientX > r.left + r.width / 2;
}

function tornarArrastavel(th, chave) {
  th.addEventListener('dragstart', (ev) => {
    arrastada = chave;
    ev.dataTransfer.setData('text/plain', chave);
    ev.dataTransfer.effectAllowed = 'move';
    th.classList.add('arrastando');
  });
  th.addEventListener('dragover', (ev) => {
    if (!arrastada || arrastada === chave) return;
    ev.preventDefault();
    const depois = caiDepois(th, ev);
    th.classList.toggle('solta-depois', depois);
    th.classList.toggle('solta-antes', !depois);
  });
  th.addEventListener('dragleave', () => th.classList.remove('solta-antes', 'solta-depois'));
  th.addEventListener('dragend', () => { arrastada = null; limparMarcas(); });
  th.addEventListener('drop', (ev) => {
    ev.preventDefault();
    const origem = arrastada;
    arrastada = null;
    limparMarcas();
    if (!origem || origem === chave) return;
    const nova = estado.colunas.filter((c) => c !== origem);
    nova.splice(nova.indexOf(chave) + (caiDepois(th, ev) ? 1 : 0), 0, origem);
    if (nova.join() !== estado.colunas.join()) definirColunas(nova);
  });
}

function desenharTabela() {
  const r = st.resp;
  const tabela = $('tabela');
  const vazio = $('tabela-vazia');
  if (!r) {
    tabela.tHead.replaceChildren();
    tabela.tBodies[0].replaceChildren();
    vazio.replaceChildren(st.erro ? el('div', { class: 'aviso erro' }, st.erro) : 'Pesquisando…');
    vazio.classList.remove('hidden');
    return;
  }
  const colunas = estado.colunas.map((chave) => COLUNAS.find((c) => c.ordem === chave))
    .filter((c) => !c.soComObra || r.com_distancia);
  tabela.tHead.replaceChildren(cabecalho(colunas, r.linhas));
  tabela.tBodies[0].replaceChildren(...r.linhas.map((l) => {
    const pode = l.na_base !== false;
    const marcada = estaMarcada(l);
    const classes = [(l.mudancas || []).length ? 'hl' : '', l.no_resultado === false ? 'fora' : '', marcada ? 'sel' : ''].join(' ').trim();
    return el('tr', { class: classes || null, title: l.no_resultado === false ? 'Saiu do resultado desta busca (situação atual)' : null },
      el('td', {}, el('input', {
        type: 'checkbox', checked: marcada, disabled: st.todos || !pode, 'aria-label': `Selecionar ${l.processo}`,
        onchange: (ev) => { if (ev.target.checked) st.sel.set(l.processo, true); else st.sel.delete(l.processo); desenhar(); },
      })),
      colunas.map((c) => el('td', { class: c.classe || null }, c.cel(l))),
      el('td', {}, pode ? el('button', { class: 'link', title: 'Baixar o KMZ deste processo', onclick: () => baixarKmz([l.processo]) }, 'KMZ') : ''));
  }));
  if (!r.linhas.length) {
    vazio.replaceChildren(st.soMudancas ? 'Nenhuma mudança nesta busca.' : 'Nenhum processo encontrado com estes filtros.');
    vazio.classList.remove('hidden');
  } else {
    vazio.classList.add('hidden');
  }
}

function desenharPaginacao() {
  const r = st.resp;
  const pag = $('paginacao');
  if (!r) { pag.replaceChildren(); return; }
  const total = Math.max(1, Math.ceil(r.total / st.porPagina));
  const ir = (p) => { st.pagina = p; pesquisar(); $('tabela-wrap').scrollTop = 0; };
  const ini = r.total ? (st.pagina - 1) * st.porPagina + 1 : 0;
  const fim = Math.min(r.total, st.pagina * st.porPagina);
  pag.replaceChildren(
    el('button', { class: 'btn alt mini', disabled: st.pagina <= 1, onclick: () => ir(1), title: 'Primeira página' }, '«'),
    el('button', { class: 'btn alt mini', disabled: st.pagina <= 1, onclick: () => ir(st.pagina - 1) }, '‹ Anterior'),
    el('span', {}, `Página ${fmtInt(st.pagina)} de ${fmtInt(total)} (${fmtInt(ini)}–${fmtInt(fim)})`),
    el('button', { class: 'btn alt mini', disabled: st.pagina >= total, onclick: () => ir(st.pagina + 1) }, 'Próxima ›'),
    el('button', { class: 'btn alt mini', disabled: st.pagina >= total, onclick: () => ir(total), title: 'Última página' }, '»'),
    el('span', { class: 'esp' }, 'Linhas por página: '),
    el('select', {
      onchange: (ev) => { st.porPagina = Number(ev.target.value); st.pagina = 1; pesquisar(); },
    }, POR_PAGINA.map((n) => el('option', { value: String(n), selected: n === st.porPagina }, String(n)))),
  );
}

// ------------------------------------------------------------------ faixa "desde … nesta busca"
function plural(n, um, varios) { return `${fmtInt(n)} ${n === 1 ? um : varios}`; }

function desenharBanner() {
  const b = $('banner-mudancas');
  const m = st.resp?.mudancas;
  if (!estado.busca || !m) { b.classList.add('hidden'); b.replaceChildren(); return; }
  const c = m.contagens;
  const nome = el('span', { class: 'note', style: 'font-size:12px' }, `Busca salva: ${estado.busca.nome}`);
  const acoes = el('span', { class: 'acoes' });
  const filhos = [];
  if (!m.data_anterior) {
    filhos.push(el('b', {}, 'Busca salva:'), estado.busca.nome,
      el('span', { class: 'obs' }, m.data_atual
        ? `Primeira foto em ${fmtData(m.data_atual)}. As mudanças aparecem a partir da próxima atualização.`
        : 'Ainda sem foto: ela é tirada quando a base da ANM estiver disponível.'));
  } else {
    const tags = [
      [c.novos, plural(c.novos, 'novo', 'novos'), 'new'],
      [c.fase_mudou, plural(c.fase_mudou, 'mudou de fase', 'mudaram de fase'), 'y'],
      [c.venceram, plural(c.venceram, 'venceu', 'venceram'), 'r'],
      [c.nova_dou, plural(c.nova_dou, 'nova publicação D.O.U.', 'novas publicações D.O.U.'), 'new'],
      [c.sairam, plural(c.sairam, 'saiu do resultado', 'saíram do resultado'), 's'],
    ].filter(([n]) => n > 0).map(([, txt, cls]) => el('span', { class: `tag ${cls}` }, txt));
    filhos.push(el('b', {}, `Desde ${fmtDiaMes(m.data_anterior)} até ${fmtDiaMes(m.data_atual)} nesta busca:`),
      ...(tags.length ? tags : [el('span', { class: 'note' }, 'sem mudanças')]));
    if (tags.length || st.soMudancas) {
      acoes.append(el('button', {
        class: 'link', onclick: () => { st.soMudancas = !st.soMudancas; st.pagina = 1; pesquisar(); },
      }, st.soMudancas ? 'mostrar todos' : 'mostrar só as mudanças'));
    }
    const base = (estado.status?.ultima_ok || '').slice(0, 10);
    if (base && m.data_atual && m.data_atual < base) {
      filhos.push(el('span', { class: 'obs' },
        `A foto de ${fmtData(base)} desta busca ainda não foi tirada; as mudanças acima vão até ${fmtData(m.data_atual)}.`));
    }
    filhos.splice(1, 0, nome);
  }
  acoes.append(el('button', { class: 'link', onclick: sairDaBusca }, 'sair da busca salva'));
  b.replaceChildren(...filhos, acoes);
  b.classList.remove('hidden');
}

// ------------------------------------------------------------------ buscas salvas (campo no topo dos filtros)
function desenharSelectBuscas() {
  const s = $('f-busca');
  const atual = estado.busca?.id;
  s.replaceChildren(el('option', { value: '' }, '— nenhuma —'),
    ...estado.buscas.map((b) => el('option', { value: String(b.id), selected: b.id === atual },
      `${b.nome ?? `Busca ${b.id}`}${b.n_processos !== null && b.n_processos !== undefined ? ` (${fmtInt(b.n_processos)})` : ''}${b.erro ? ' — com erro' : ''}`)));
  s.value = atual ? String(atual) : '';
}

export async function carregarBuscas() {
  // falha na leitura: a lista anterior continua (o aviso de grupos usa ela) e o erro fica em estado.erroBuscas
  try {
    estado.buscas = await api.get('/api/buscas');
    estado.buscasCarregadas = true;
    estado.erroBuscas = null;
  } catch (e) {
    estado.erroBuscas = e.message;
    console.warn('buscas salvas:', e.message);
  }
  desenharSelectBuscas();
  emitir('buscas', estado.buscas);
}

/** Abre uma busca salva: preenche os filtros e pesquisa com busca_id (sem mandar filtros). */
export async function abrirBusca(id) {
  try {
    const b = await api.get(`/api/buscas/${id}`);
    escreverFiltros(b.filtros);
    definirCriterios({ filtros: b.filtros, obra: b.obra, busca: { id: b.id, nome: b.nome } });
  } catch (e) {
    mostrarAviso('erro', `Não foi possível abrir a busca salva: ${e.message}`);
    desenharSelectBuscas();
  }
}

function sairDaBusca() {
  definirCriterios({});  // mesmos filtros e obra, sem busca salva
}

// ------------------------------------------------------------------ salvar busca (formulário simples)
/**
 * Formulário "Salvar busca". Na Pesquisa salva o que está nos campos de filtro; o Mapa passa
 * {filtros: estado.filtros, lugar: elemento onde o formulário aparece, onde: id da caixa de avisos}.
 */
export function abrirFormSalvar({ filtros = lerFiltros(), lugar = null, onde } = {}) {
  if (!filtros) return;
  const caixa = $('form-salvar') || el('div', { id: 'form-salvar', class: 'obra-info' });
  const nome = el('input', { type: 'text', maxlength: '200', placeholder: 'Nome da busca', value: estado.busca?.nome || '' });
  const msg = el('div', { class: 'erro-campo hidden' });
  const salvar = async () => {
    if (!nome.value.trim()) { msg.textContent = 'Dê um nome à busca.'; msg.classList.remove('hidden'); return; }
    try {
      const r = await api.post('/api/buscas', { nome: nome.value.trim(), filtros, obra: estado.obra });
      caixa.remove();
      await carregarBuscas();
      definirCriterios({ filtros, busca: { id: r.id, nome: nome.value.trim() } });
      desenharSelectBuscas();
      mostrarAviso('info', `Busca “${nome.value.trim()}” salva. Ela será atualizada todo dia.`, 6000, onde);
      if (r.aviso) mostrarAviso('erro', r.aviso, 0, onde);  // salva, mas sem a foto de hoje
    } catch (e) {
      msg.textContent = e.message; msg.classList.remove('hidden');
    }
  };
  nome.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') salvar(); if (ev.key === 'Escape') caixa.remove(); });
  caixa.replaceChildren(el('div', {}, 'Salvar os filtros atuais', estado.obra ? ' e a obra' : '', ' como:'), nome,
    el('div', { style: 'display:flex;gap:6px;margin-top:6px' },
      el('button', { class: 'btn mini', onclick: salvar }, 'Salvar'),
      el('button', { class: 'btn alt mini', onclick: () => caixa.remove() }, 'Cancelar')), msg);
  if (lugar) lugar.replaceChildren(caixa);
  else $('filtros').querySelector('.botoes-filtro').after(caixa);
  nome.focus();
}

function desenharObra() {
  const o = estado.obra;
  const caixa = $('obra-info');
  if (!o) { caixa.classList.add('hidden'); caixa.replaceChildren(); return; }
  const f = (n) => n.toFixed(5).replace('.', ',');
  caixa.replaceChildren(el('div', {}, el('b', {}, 'Obra: '), o.nome ? [o.nome, el('br')] : null,
    `${f(o.lat)}; ${f(o.lon)} · raio ${String(o.raio_km).replace('.', ',')} km`),
    el('button', { class: 'link', onclick: () => definirCriterios({ obra: null }) }, 'remover obra'));
  caixa.classList.remove('hidden');
}

// ------------------------------------------------------------------ exportações
/** Corpo de exportação: selecionados (na ordem da tela) ou todos (processos: null). */
export function selecaoParaExportar() {
  const r = st.resp;
  if (st.todos || !st.sel.size) return { processos: null, n: r?.total_resultado ?? 0, ordem: st.ordem };
  const padrao = { coluna: estado.obra ? 'distancia_km' : 'processo', desc: false };
  return { processos: [...st.sel.keys()], n: st.sel.size, ordem: st.ordem || padrao };
}

export const temSelecao = () => st.todos || st.sel.size > 0;

// ------------------------------------------------------------------ início
export function iniciarPesquisa() {
  iniciarFiltros();
  // o KMZ do painel de detalhes mostra o progresso na aba de onde o painel foi aberto
  definirAcaoKmz((p) => baixarKmz([p], {}, estado.aba === 'mapa' ? 'mapa-avisos' : undefined));
  ouvir('exportacao', desenharContador);

  const aplicar = () => {
    const f = lerFiltros();
    if (!f) return;
    $('form-salvar')?.remove();
    if (estado.busca && mesmosFiltros(f, estado.filtros)) { pesquisar(); return; }
    definirCriterios({ filtros: f });
  };
  $('b-pesquisar').addEventListener('click', aplicar);
  for (const id of ['f-texto', 'f-area-min', 'f-area-max']) {
    $(id).addEventListener('keydown', (ev) => { if (ev.key === 'Enter') aplicar(); });
  }
  $('b-limpar').addEventListener('click', () => { limparFiltros(); aplicar(); });
  $('b-salvar').addEventListener('click', () => abrirFormSalvar());
  $('f-busca').addEventListener('change', (ev) => {
    if (ev.target.value) abrirBusca(Number(ev.target.value));
    else sairDaBusca();
  });
  $('b-todos').addEventListener('click', () => {
    if (st.todos) limparSelecao(); else { st.todos = true; st.sel.clear(); }
    desenhar();
  });
  $('b-excel').addEventListener('click', () => baixarExcel(selecaoParaExportar()));
  $('b-kmz').addEventListener('click', () => {
    if (!temSelecao()) {
      mostrarAviso('erro', 'Marque os processos que vão para o KMZ (ou use “Selecionar todos”). Para um processo só, use o link KMZ no fim da linha.', 8000);
      return;
    }
    const s = selecaoParaExportar();
    baixarKmz(s.processos, s);
  });
  $('b-mapa').addEventListener('click', () => mostrarAba('mapa'));
  $('b-colunas-padrao').addEventListener('click', () => definirColunas(CHAVES_PADRAO));
  ouvir('colunas', desenhar);

  // filtros/obra/busca mudaram: seleção zerada, página 1
  ouvir('criterios', () => {
    limparSelecao();
    st.pagina = 1;
    st.soMudancas = false;
    st.resp = null;
    st.erro = null;
    st.carregando = true;
    desenhar();  // tira a tabela antiga já: nada dela pode ser marcado/exportado sob os critérios novos
    desenharSelectBuscas();
    desenharObra();
    pesquisarQuandoVisivel();
  });
  ouvir('base-nova', pesquisarQuandoVisivel);
  ouvir('resultado-mudou', pesquisarQuandoVisivel);   // grupos de substâncias alterados
  ouvir('busca-renomeada', () => { desenharBanner(); desenharSelectBuscas(); });
  ouvir('aba', (aba) => { if (aba === 'pesquisa' && st.pendente) pesquisar(); });
  pesquisarQuandoVisivel();
}
