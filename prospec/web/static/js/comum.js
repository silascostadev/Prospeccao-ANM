// Utilidades compartilhadas por todas as abas: DOM seguro, formatação pt-BR e chamadas à API.
// Regra: dado vindo da ANM/API entra no DOM só como texto (textContent / nós de texto), nunca como HTML.

/** Cria um elemento. attrs: {class, title, onclick, dataset:{...}, ...}; filhos: nós, strings ou null. */
export function el(tag, attrs = {}, ...filhos) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'class') e.className = v;
    else if (k === 'dataset') Object.assign(e.dataset, v);
    else if (k.startsWith('on') && typeof v === 'function') e.addEventListener(k.slice(2), v);
    else if (k in e && typeof v !== 'string') e[k] = v;        // checked, disabled, value…
    else e.setAttribute(k, v === true ? '' : String(v));
  }
  for (const f of filhos.flat(Infinity)) {
    if (f === null || f === undefined || f === false) continue;
    e.append(f instanceof Node ? f : document.createTextNode(String(f)));
  }
  return e;
}

export const $ = (id) => document.getElementById(id);

// ---------------------------------------------------------------- formatação
const NUM2 = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const NUM1 = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const INT = new Intl.NumberFormat('pt-BR');

export const fmtInt = (n) => (n === null || n === undefined ? '—' : INT.format(n));
export const fmtArea = (n) => (n === null || n === undefined ? '' : NUM2.format(n));
export const fmtKm = (n) => (n === null || n === undefined ? '' : `${NUM1.format(n)} km`);
export const fmtNum = (n) => (n === null || n === undefined ? '' : String(n).replace('.', ','));

/** "2026-12-13" ou "2026-12-13T16:51:04" -> "13/12/2026"; outro texto fica como está. */
export function fmtData(iso) {
  if (!iso) return '';
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso));
  return m ? `${m[3]}/${m[2]}/${m[1]}` : String(iso);
}

/** "2026-12-13T16:51:04" -> "16:51". */
export function fmtHora(iso) {
  const m = /T(\d{2}):(\d{2})/.exec(String(iso || ''));
  return m ? `${m[1]}:${m[2]}` : '';
}

/** "2026-12-13" -> "13/12". */
export function fmtDiaMes(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ''));
  return m ? `${m[3]}/${m[2]}` : '';
}

/** Data local de hoje como "AAAA-MM-DD". */
export function hojeIso(d = new Date()) {
  const p = (x) => String(x).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

/** Dias de "AAAA-MM-DD" a "AAAA-MM-DD" (b - a). */
export function diasEntre(a, b) {
  const t = (s) => Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10));
  return Math.round((t(b) - t(a)) / 86400000);
}

/** "831204/2019" -> "831.204/2019" (só exibição; a API recebe o número sem ponto). */
export function fmtProcesso(p) {
  const m = /^(\d{1,3})(\d{3})\/(\d{4})$/.exec(String(p || ''));
  return m ? `${m[1]}.${m[2]}/${m[3]}` : String(p || '');
}

/** "48,9", "48.9", "1.234,5", "1.000" (mil) -> número; "" -> null; inválido -> NaN. */
export function lerNumero(texto) {
  let t = String(texto || '').trim().replace(/\s/g, '');
  if (!t) return null;
  if (t.includes(',')) t = t.replace(/\./g, '').replace(',', '.');
  else if (/^\d{1,3}(\.\d{3})+$/.test(t)) t = t.replace(/\./g, '');  // pontos de milhar (pt-BR)
  return /^\d+(\.\d+)?$/.test(t) ? Number(t) : NaN;
}

/** Texto sem acentos e em minúsculas (para filtrar listas). */
export const semAcento = (s) => String(s).normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

export const CLASSE_SELO = { 'Válido': 'g', 'Sem vencimento': 'y', 'Vencido': 'r', 'Sem título': 's' };
export const tagSelo = (selo) => (selo ? el('span', { class: `tag ${CLASSE_SELO[selo] || 's'}` }, selo) : '');

// ---------------------------------------------------------------- avisos da atualização da base
/** Tipo de um aviso de status.json["avisos"], para mostrá-los separados por assunto. */
export function tipoAviso(texto) {
  const t = String(texto || '');
  if (/situação de título desconhecida/i.test(t)) return 'Situação de título desconhecida';
  if (/recálculo das buscas salvas/i.test(t)) return 'Buscas salvas';
  if (/ilegív/i.test(t)) return 'Data ilegível';
  if (/Cadastro Mineiro|sem geometria/i.test(t)) return 'Dados incompletos da ANM';
  return 'Outro aviso';
}

// ---------------------------------------------------------------- avisos (progresso, erros, informação)
/**
 * Mostra um aviso em `onde` (padrão: acima da tabela da Pesquisa). tipo: 'erro' | 'info' | 'progresso'.
 * Devolve {texto(t), fechar()}.
 */
export function mostrarAviso(tipo, conteudo, someEmMs, onde = 'avisos-resultado') {
  const caixa = el('div', { class: `aviso ${tipo === 'progresso' ? 'info' : tipo}`, role: tipo === 'erro' ? 'alert' : 'status' });
  const texto = el('span', {}, conteudo);
  caixa.append(tipo === 'progresso' ? el('span', { class: 'girando' }) : '', texto);
  if (tipo !== 'progresso') caixa.append(el('button', { class: 'link', onclick: () => caixa.remove(), title: 'Fechar' }, '✕'));
  $(onde).append(caixa);
  if (someEmMs) setTimeout(() => caixa.remove(), someEmMs);
  return { texto: (t) => { texto.textContent = t; }, fechar: () => caixa.remove() };
}

// ---------------------------------------------------------------- API
export class ErroApi extends Error {
  constructor(mensagem, status) { super(mensagem); this.status = status; }
}

async function lerErro(r) {
  try {
    const d = await r.json();
    if (d && typeof d.detail === 'string') return new ErroApi(d.detail, r.status);
  } catch (_) { /* resposta sem JSON */ }
  return new ErroApi(`O servidor respondeu com erro ${r.status}.`, r.status);
}

async function chamar(metodo, url, corpo) {
  let r;
  try {
    r = await fetch(url, {
      method: metodo,
      headers: corpo === undefined ? {} : { 'Content-Type': 'application/json' },
      body: corpo === undefined ? undefined : JSON.stringify(corpo),
    });
  } catch (_) {
    throw new ErroApi('Sem conexão com o app. Confira se a janela do Iniciar.bat continua aberta.', 0);
  }
  if (!r.ok) throw await lerErro(r);
  return r;
}

export const api = {
  get: async (url) => (await chamar('GET', url)).json(),
  post: async (url, corpo) => (await chamar('POST', url, corpo ?? {})).json(),
  put: async (url, corpo) => (await chamar('PUT', url, corpo)).json(),
  del: async (url) => (await chamar('DELETE', url)).json(),
  /** POST que devolve um arquivo: baixa com o nome do Content-Disposition. */
  async baixar(url, corpo, nomePadrao) {
    const r = await chamar('POST', url, corpo);
    const blob = await r.blob();
    const m = /filename="?([^";]+)"?/.exec(r.headers.get('Content-Disposition') || '');
    const nome = m ? m[1] : nomePadrao;
    const href = URL.createObjectURL(blob);
    const a = el('a', { href, download: nome });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(href), 60000);
    return nome;
  },
};
