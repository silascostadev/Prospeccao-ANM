// Escolha múltipla com chips: campo de texto com sugestões (busca sem acento) + chips removíveis.
import { el, semAcento } from './comum.js';

const MAX_SUGESTOES = 80;

/**
 * criarMulti(container, {placeholder}) -> controle com:
 *   definirOpcoes([{valor, rotulo, tipo?, classe?}]), valores(), definirValores([valor]),
 *   aoMudar(fn), habilitar(bool, placeholder?)
 */
export function criarMulti(container, { placeholder = '+ adicionar' } = {}) {
  let opcoes = [];
  let porValor = new Map();
  let escolhidos = [];
  let ativo = -1;
  let visiveis = [];
  const ouvintes = [];

  const chips = el('div', { class: 'chips' });
  const entrada = el('input', { type: 'text', placeholder, autocomplete: 'off', spellcheck: 'false' });
  const lista = el('div', { class: 'sugestoes hidden', role: 'listbox' });
  container.replaceChildren(el('div', { class: 'multi' }, chips, entrada, lista));

  const avisar = () => ouvintes.forEach((fn) => fn(valores()));
  const valores = () => [...escolhidos];

  function desenharChips() {
    chips.replaceChildren(...escolhidos.map((v) => {
      const o = porValor.get(v);
      return el('span', { class: `chip ${o?.classe || ''}`, title: o?.tipo ? `${o.rotulo} (${o.tipo})` : v },
        o ? o.rotulo : v,
        el('button', { type: 'button', title: 'Remover', 'aria-label': 'Remover',
          onclick: () => { escolhidos = escolhidos.filter((x) => x !== v); desenharChips(); avisar(); } }, '✕'));
    }));
  }

  function fecharLista() { lista.classList.add('hidden'); ativo = -1; }

  function desenharLista() {
    const termo = semAcento(entrada.value.trim());
    const ja = new Set(escolhidos);
    visiveis = [];
    for (const o of opcoes) {
      if (ja.has(o.valor)) continue;
      if (termo && !o.busca.includes(termo)) continue;
      visiveis.push(o);
      if (visiveis.length >= MAX_SUGESTOES) break;
    }
    ativo = visiveis.length ? 0 : -1;
    const itens = visiveis.map((o, i) => el('div', {
      class: i === ativo ? 'ativo' : '', role: 'option',
      onmousedown: (ev) => { ev.preventDefault(); escolher(o.valor); },
    }, o.rotulo, o.tipo ? el('span', { class: 'tipo' }, o.tipo) : null));
    if (!itens.length) itens.push(el('div', { class: 'nada' }, termo ? 'Nada encontrado.' : 'Nenhuma opção.'));
    lista.replaceChildren(...itens);
    lista.classList.remove('hidden');
  }

  function marcarAtivo(novo) {
    const itens = lista.children;
    if (!visiveis.length) return;
    if (ativo >= 0 && itens[ativo]) itens[ativo].classList.remove('ativo');
    ativo = (novo + visiveis.length) % visiveis.length;
    itens[ativo].classList.add('ativo');
    itens[ativo].scrollIntoView({ block: 'nearest' });
  }

  function escolher(valor) {
    if (!escolhidos.includes(valor)) escolhidos.push(valor);
    entrada.value = '';
    desenharChips();
    desenharLista();
    avisar();
  }

  entrada.addEventListener('focus', desenharLista);
  entrada.addEventListener('input', desenharLista);
  entrada.addEventListener('blur', fecharLista);
  entrada.addEventListener('keydown', (ev) => {
    if (ev.key === 'ArrowDown') { ev.preventDefault(); if (lista.classList.contains('hidden')) desenharLista(); else marcarAtivo(ativo + 1); }
    else if (ev.key === 'ArrowUp') { ev.preventDefault(); marcarAtivo(ativo - 1); }
    else if (ev.key === 'Enter') {
      if (!lista.classList.contains('hidden') && ativo >= 0 && visiveis[ativo]) { ev.preventDefault(); ev.stopPropagation(); escolher(visiveis[ativo].valor); }
    } else if (ev.key === 'Escape') fecharLista();
    else if (ev.key === 'Backspace' && !entrada.value && escolhidos.length) {
      escolhidos.pop(); desenharChips(); avisar();
    }
  });

  return {
    definirOpcoes(novas) {
      opcoes = novas.map((o) => ({ ...o, busca: semAcento(`${o.rotulo} ${o.tipo || ''}`) }));
      porValor = new Map(opcoes.map((o) => [o.valor, o]));
      desenharChips();
    },
    valores,
    definirValores(vals) { escolhidos = [...new Set(vals || [])]; desenharChips(); },
    /** Mantém só os escolhidos que existem nas opções atuais. */
    manterSoExistentes() {
      const antes = escolhidos.length;
      escolhidos = escolhidos.filter((v) => porValor.has(v));
      desenharChips();
      if (escolhidos.length !== antes) avisar();
    },
    aoMudar(fn) { ouvintes.push(fn); },
    habilitar(sim, texto) {
      entrada.disabled = !sim;
      entrada.placeholder = texto || placeholder;
      if (!sim) fecharLista();
    },
  };
}
