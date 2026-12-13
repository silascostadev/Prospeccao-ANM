// Painel de detalhes do processo (aberto ao clicar no nº do processo, na tabela ou no mapa).
import { $, el, api, fmtData, fmtArea, fmtProcesso, tagSelo } from './comum.js';

let pedido = 0;
let aoBaixarKmz = null;

/** Quem abre o painel pode oferecer o botão KMZ (recebe o nº do processo). */
export function definirAcaoKmz(fn) { aoBaixarKmz = fn; }

function fechar() {
  pedido++;
  const p = $('painel-detalhes');
  p.classList.add('hidden');
  p.replaceChildren();
  document.removeEventListener('keydown', teclaEsc);
}

function teclaEsc(ev) { if (ev.key === 'Escape') fechar(); }

function tabela(cabecalhos, linhas, classeLinha) {
  if (!linhas.length) return el('div', { class: 'note' }, 'Nenhum registro.');
  return el('table', {},
    el('thead', {}, el('tr', {}, cabecalhos.map((c) => el('th', {}, c)))),
    el('tbody', {}, linhas.map((cels, i) => el('tr', { class: classeLinha ? classeLinha(i) : null },
      cels.map((c) => el('td', {}, c ?? ''))))));
}

function montar(processo, d) {
  const l = d.processo;
  const corpo = el('div', { class: 'corpo' });
  const dados = [
    ['Fase atual', l.fase], ['Validade', tagSelo(l.selo)], ['Vencimento', l.vencimento_texto],
    ['D.O.U.', l.dou_data ? `Sim · ${fmtData(l.dou_data)}` : 'Não'],
    ['Substância', l.substancias], ['Tipo de uso', l.usos],
    ['Área (ha)', fmtArea(l.area_ha)], ['Titular', l.titular], ['CPF/CNPJ', l.titular_doc],
    ['Arrendatário (CPF/CNPJ)', l.arrendatario_texto], ['Município', l.municipios], ['UF', l.uf],
  ].filter(([, v]) => v !== null && v !== undefined && v !== '');
  corpo.append(el('dl', {}, dados.map(([k, v]) => [el('dt', {}, k), el('dd', {}, v)])));

  corpo.append(el('h4', {}, `Títulos (${d.titulos.length})`),
    tabela(['Número', 'Descrição', 'Tipo', 'Situação', 'Publicação', 'Vencimento'],
      d.titulos.map((t) => [t.numero, t.descricao, t.tipo, t.situacao, fmtData(t.data_publicacao),
        t.vencimento_texto ?? fmtData(t.vencimento)])));

  const nDou = d.eventos.filter((e) => e.eh_dou).length;
  corpo.append(el('h4', {}, `Eventos (${d.eventos.length}${nDou ? `, ${nDou} publicação(ões) no D.O.U. em destaque` : ''})`),
    tabela(['Data', 'Evento'],
      d.eventos.map((e) => [fmtData(e.data), el('div', {},
        e.eh_dou ? el('span', { class: 'tag new', style: 'margin-right:6px' }, 'D.O.U.') : null,
        e.descricao ?? '',
        e.eh_dou && e.texto_dou ? el('div', { class: 'texto-dou' }, e.texto_dou) : null)]),
      (i) => (d.eventos[i].eh_dou ? 'dou' : null)));

  corpo.append(el('h4', {}, 'Substâncias e usos'),
    tabela(['Substância', 'Tipo de uso'], d.substancias.map((s) => [s.substancia, s.uso])));
  corpo.append(el('h4', {}, 'Pessoas'),
    tabela(['Tipo', 'Nome', 'CPF/CNPJ'], d.pessoas.map((p) => [p.tipo, p.nome, p.documento])));
  corpo.append(el('h4', {}, 'Municípios'),
    tabela(['Município', 'UF'], d.municipios.map((m) => [m.municipio, m.uf])));
  return corpo;
}

export async function abrirDetalhes(processo) {
  const meu = ++pedido;
  const p = $('painel-detalhes');
  const corpo = el('div', { class: 'corpo' }, el('div', { class: 'aviso info' }, el('span', { class: 'girando' }), 'Carregando…'));
  const topo = el('div', { class: 'topo' },
    el('h3', {}, `Processo ${fmtProcesso(processo)}`),
    aoBaixarKmz ? el('button', { class: 'btn alt mini', onclick: () => aoBaixarKmz(processo) }, '⬇ KMZ') : null,
    el('button', { class: 'btn alt mini fechar', onclick: fechar, title: 'Fechar (Esc)' }, '✕ Fechar'));
  const painel = el('div', { class: 'painel', role: 'dialog', 'aria-label': `Detalhes do processo ${processo}` }, topo, corpo);
  p.replaceChildren(el('div', { class: 'painel-fundo', onclick: fechar }), painel);
  p.classList.remove('hidden');
  document.addEventListener('keydown', teclaEsc);
  try {
    const d = await api.get(`/api/processo?p=${encodeURIComponent(processo)}`);
    if (meu !== pedido) return;
    topo.querySelector('h3').after(tagSelo(d.processo.selo));
    corpo.replaceWith(montar(processo, d));
  } catch (e) {
    if (meu !== pedido) return;
    corpo.replaceChildren(el('div', { class: 'aviso erro' }, e.message));
  }
}
