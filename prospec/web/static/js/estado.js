// Estado compartilhado entre as abas (Pesquisa, Mapa, Buscas salvas).
//
// - `criterios` são os filtros + a obra da pesquisa em vigor. A aba Pesquisa edita os filtros; a aba
//   Mapa (Tarefa 11) define a obra; abrir uma busca salva troca os dois de uma vez.
// - `busca` é a busca salva em exibição ({id, nome}) ou null. Mudar os critérios à mão sai dela.
// - Quem quiser reagir usa ouvir('criterios', fn) / ouvir('aba', fn) / ouvir('opcoes', fn) /
//   ouvir('buscas', fn) / ouvir('status', fn).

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

export const estado = {
  opcoes: null,              // /api/opcoes (null enquanto não carregou ou sem base)
  status: null,              // /api/status
  buscas: [],                // /api/buscas (resumo das buscas salvas)
  filtros: filtrosPadrao(),
  obra: null,                // {lat, lon, raio_km, nome?} ou null (nome = endereço escolhido, só rótulo)
  busca: null,               // {id, nome} da busca salva em exibição, ou null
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

export function mostrarAba(aba) {
  estado.aba = aba;
  emitir('aba', aba);
}
