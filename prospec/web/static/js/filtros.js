// Barra de filtros da aba Pesquisa: monta os campos a partir de /api/opcoes, lê e escreve os filtros.
import { $, el, lerNumero, CLASSE_SELO } from './comum.js';
import { estado, SELOS, filtrosPadrao } from './estado.js';
import { criarMulti } from './multi.js';

let mSubst, mUsos, mUfs, mMun;
let fasesConhecidas = [];

export function iniciarFiltros() {
  mSubst = criarMulti($('f-substancias'), { placeholder: '+ adicionar substância ou grupo' });
  mUsos = criarMulti($('f-usos'), { placeholder: '+ adicionar tipo de uso' });
  mUfs = criarMulti($('f-ufs'), { placeholder: '+ UF' });
  mMun = criarMulti($('f-municipios'), { placeholder: 'Municípios (vários)' });
  mUfs.aoMudar(() => { atualizarMunicipios(); mMun.manterSoExistentes(); });
  $('f-selos').replaceChildren(...SELOS.map((s) => el('label', {},
    el('input', { type: 'checkbox', class: 'f-selo', value: s }), ' ',
    el('span', { class: `tag ${CLASSE_SELO[s]}` }, s),
    s === 'Válido' ? ' (inclui "Indeterminado")' : null)));
  desenharFases([]);
  atualizarMunicipios();
  escreverFiltros(estado.filtros);
}

function desenharFases(marcadas) {
  const todas = [...fasesConhecidas];
  for (const f of marcadas) if (!todas.includes(f)) todas.push(f);
  const caixa = $('f-fases');
  if (!todas.length) {
    caixa.replaceChildren(el('span', { class: 'note' }, estado.opcoes ? 'Nenhuma fase na base.' : 'Aguardando a base da ANM…'));
    return;
  }
  caixa.replaceChildren(...todas.map((f) => el('label', {},
    el('input', { type: 'checkbox', class: 'f-fase', value: f, checked: marcadas.includes(f) }), ' ', f)));
}

function atualizarMunicipios() {
  const ufs = mUfs.valores();
  const porNome = new Map();
  for (const uf of ufs) {
    for (const nome of estado.opcoes?.municipios?.[uf] || []) {
      if (!porNome.has(nome)) porNome.set(nome, []);
      porNome.get(nome).push(uf);
    }
  }
  const nomes = [...porNome.keys()].sort((a, b) => a.localeCompare(b, 'pt-BR', { sensitivity: 'base' }));
  mMun.definirOpcoes(nomes.map((n) => ({ valor: n, rotulo: n, tipo: ufs.length > 1 ? porNome.get(n).join(', ') : null })));
  mMun.habilitar(ufs.length > 0, ufs.length ? 'Municípios (vários)' : 'Municípios: escolha a UF primeiro');
}

/** Recebe /api/opcoes (ou null sem base) e refaz as listas, mantendo o que está marcado. */
export function definirOpcoes(opcoes) {
  const atuais = lerFiltrosSemValidar();
  fasesConhecidas = opcoes?.fases || [];
  const grupos = Object.keys(opcoes?.grupos || {});
  mSubst.definirOpcoes([
    ...grupos.map((g) => ({ valor: `grupo:${g}`, rotulo: g, tipo: 'grupo', classe: 'grupo' })),
    ...(opcoes?.substancias || []).map((s) => ({ valor: s, rotulo: s })),
  ]);
  mUsos.definirOpcoes((opcoes?.usos || []).map((u) => ({ valor: u, rotulo: u })));
  mUfs.definirOpcoes((opcoes?.ufs || []).map((u) => ({ valor: u, rotulo: u })));
  desenharFases(atuais.fases);
  atualizarMunicipios();
}

function fmtCampoNumero(n) {
  return n === null || n === undefined ? '' : String(n).replace('.', ',');
}

/** Preenche os campos com os filtros (por exemplo, os de uma busca salva). */
export function escreverFiltros(f) {
  desenharFases(f.fases || []);
  for (const c of document.querySelectorAll('.f-selo')) c.checked = (f.selos || []).includes(c.value);
  $('f-vence90').checked = f.vence_em_dias !== null && f.vence_em_dias !== undefined;
  $('f-vence90').dataset.dias = f.vence_em_dias ?? 90;
  mSubst.definirValores(f.substancias);
  mUsos.definirValores(f.usos);
  mUfs.definirValores(f.ufs);
  atualizarMunicipios();
  mMun.definirValores(f.municipios);
  $('f-area-min').value = fmtCampoNumero(f.area_min);
  $('f-area-max').value = fmtCampoNumero(f.area_max);
  $('f-texto').value = f.texto || '';
  $('f-dou').value = f.dou || 'tanto_faz';
  mostrarErroArea(null);
}

function lerFiltrosSemValidar() {
  const min = lerNumero($('f-area-min').value);
  const max = lerNumero($('f-area-max').value);
  const dias = Number($('f-vence90').dataset.dias) || 90;
  return {
    fases: [...document.querySelectorAll('.f-fase:checked')].map((c) => c.value),
    selos: [...document.querySelectorAll('.f-selo:checked')].map((c) => c.value),
    vence_em_dias: $('f-vence90').checked ? dias : null,
    substancias: mSubst.valores(),
    usos: mUsos.valores(),
    ufs: mUfs.valores(),
    municipios: mUfs.valores().length ? mMun.valores() : [],
    area_min: Number.isNaN(min) ? null : min,
    area_max: Number.isNaN(max) ? null : max,
    texto: $('f-texto').value.trim() || null,
    dou: $('f-dou').value,
    _minInvalido: Number.isNaN(min),
    _maxInvalido: Number.isNaN(max),
  };
}

function mostrarErroArea(msg) {
  const e = $('f-area-erro');
  e.textContent = msg || '';
  e.classList.toggle('hidden', !msg);
}

/** Filtros dos campos; null (e mensagem no campo) se a área estiver inválida. */
export function lerFiltros() {
  const f = lerFiltrosSemValidar();
  let erro = null;
  if (f._minInvalido) erro = 'Área mínima: use um número, por exemplo 48,9.';
  else if (f._maxInvalido) erro = 'Área máxima: use um número, por exemplo 48,9.';
  else if (f.area_min !== null && f.area_max !== null && f.area_min > f.area_max) erro = 'A área mínima não pode ser maior que a máxima.';
  mostrarErroArea(erro);
  if (erro) return null;
  delete f._minInvalido;
  delete f._maxInvalido;
  return f;
}

export function limparFiltros() {
  escreverFiltros(filtrosPadrao());
}

/** Mesmos filtros? (compara como a API os vê; listas sem ordem). */
export function mesmosFiltros(a, b) {
  const norm = (f) => JSON.stringify(Object.keys(filtrosPadrao()).sort().map((k) => {
    const v = f[k];
    return Array.isArray(v) ? [...v].sort() : (v ?? null);
  }));
  return norm(a) === norm(b);
}
