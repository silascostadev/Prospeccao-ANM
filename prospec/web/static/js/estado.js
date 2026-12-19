// Estado compartilhado entre as abas (Pesquisa, Mapa, Buscas salvas).
//
// - `criterios` são os filtros + a obra da pesquisa em vigor. A aba Pesquisa edita os filtros; a aba
//   Mapa (Tarefa 11) define a obra; abrir uma busca salva troca os dois de uma vez.
// - `busca` é a busca salva em exibição ({id, nome}) ou null. Mudar os critérios à mão sai dela.
// - Quem quiser reagir usa ouvir('criterios', fn) / ouvir('aba', fn) / ouvir('opcoes', fn) /
//   ouvir('buscas', fn) / ouvir('status', fn).

import { api, mostrarAviso } from './comum.js';

// mesma ordem e mesma regra de prospec/ordem_colunas.py
export const CHAVES_PADRAO = ['processo', 'fase', 'selo', 'vencimento', 'dou_data', 'substancias', 'usos', 'area_ha',
  'titular', 'titular_doc', 'arrendatario', 'municipios', 'uf', 'distancia_km'];

/** Todas as chaves, uma vez cada, na ordem de `lista`; a que falta entra depois da que a precede no padrão. */
export function normalizarColunas(lista) {
  const ordem = [...new Set((lista || []).filter((c) => CHAVES_PADRAO.includes(c)))];
  if (!ordem.length) return [...CHAVES_PADRAO];
  CHAVES_PADRAO.forEach((chave, i) => {
    if (!ordem.includes(chave)) ordem.splice(i ? ordem.indexOf(CHAVES_PADRAO[i - 1]) + 1 : 0, 0, chave);
  });
  return ordem;
}

export const SELOS = ['Válido', 'Sem vencimento', 'Vencido', 'Sem título'];
export const SELOS_PADRAO = ['Válido', 'Sem vencimento'];

export function filtrosPadrao() {
  return {
    fases: [], selos: [...SELOS_PADRAO], vence_em_dias: null, substancias: [], usos: [], ufs: [],
    municipios: [], area_min: null, area_max: null, texto: null, dou: 'tanto_faz',
  };
}

/** Filtros completos (chaves que faltam ficam no padrão), como a API os aceita. */
export function normalizarFiltros(f) {
  const base = filtrosPadrao();
  for (const k of Object.keys(base)) if (f && f[k] !== undefined) base[k] = f[k];
  return base;
}

/** Filtros em frases curtas (para chips de resumo no Mapa e nas Buscas salvas). */
export function resumoFiltros(filtros) {
  const f = normalizarFiltros(filtros);
  const num = (n) => String(n).replace('.', ',');
  return [
    ...f.fases,
    f.selos.length ? f.selos.join(' + ') : 'Todos os selos',
    f.vence_em_dias !== null && f.vence_em_dias !== undefined ? `Vence em até ${f.vence_em_dias} dias` : null,
    ...f.substancias.map((s) => (s.startsWith('grupo:') ? s.slice(6) : s)),
    ...f.usos,
    ...f.ufs,
    ...f.municipios,
    f.area_min !== null && f.area_max !== null ? `Área ${num(f.area_min)}–${num(f.area_max)} ha`
      : f.area_min !== null ? `Área ≥ ${num(f.area_min)} ha`
        : f.area_max !== null ? `Área ≤ ${num(f.area_max)} ha` : null,
    f.texto ? `“${f.texto}”` : null,
    f.dou === 'com' ? 'Com publicação D.O.U.' : f.dou === 'sem' ? 'Sem publicação D.O.U.' : null,
  ].filter(Boolean);
}

export const estado = {
  opcoes: null,              // /api/opcoes (null enquanto não carregou ou sem base)
  status: null,              // /api/status
  buscas: [],                // /api/buscas (resumo das buscas salvas); numa falha fica a última lista lida
  buscasCarregadas: false,   // a lista já foi lida com sucesso alguma vez
  erroBuscas: null,          // mensagem da última leitura que falhou (null = a última deu certo)
  filtros: filtrosPadrao(),
  obra: null,                // {lat, lon, raio_km, nome?} ou null (nome = endereço escolhido, só rótulo)
  busca: null,               // {id, nome} da busca salva em exibição, ou null
  colunas: [...CHAVES_PADRAO], // ordem das colunas na tabela e no Excel
  aba: 'pesquisa',
};

const ouvintes = new Map();
export function ouvir(evento, fn) {
  if (!ouvintes.has(evento)) ouvintes.set(evento, []);
  ouvintes.get(evento).push(fn);
}
export function emitir(evento, dados) {
  for (const fn of ouvintes.get(evento) || []) {
    try { fn(dados); } catch (e) { console.error(`erro ao tratar "${evento}"`, e); }
  }
}

/**
 * Troca os critérios da pesquisa. {filtros?, obra?, busca?}: as chaves ausentes ficam como estão,
 * exceto `busca`, que vira null (critérios mudados à mão não são mais a busca salva).
 */
export function definirCriterios({ filtros, obra, busca = null } = {}) {
  if (filtros !== undefined) estado.filtros = normalizarFiltros(filtros);
  if (obra !== undefined) estado.obra = obra;
  estado.busca = busca;
  emitir('criterios', { ...estado });
}

/** Corpo {filtros, obra} para /api/pesquisar, /api/geojson e exportações. */
export function corpoCriterios() {
  return { filtros: estado.filtros, obra: estado.obra };
}

/** Troca a ordem das colunas. `gravar: false` só na carga (a ordem acabou de vir do servidor). */
export async function definirColunas(lista, { gravar = true } = {}) {
  estado.colunas = normalizarColunas(lista);
  emitir('colunas', estado.colunas);
  if (!gravar) return;
  try {
    await api.put('/api/colunas', { colunas: estado.colunas });
  } catch (e) {
    mostrarAviso('erro', `A ordem das colunas não pôde ser gravada: ${e.message} Ela vale só até recarregar a página.`, 8000);
  }
}

export function mostrarAba(aba) {
  estado.aba = aba;
  emitir('aba', aba);
}
