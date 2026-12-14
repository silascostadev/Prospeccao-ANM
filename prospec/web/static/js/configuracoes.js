// Tela de Configurações: horário da atualização diária (registra a tarefa no Windows ao salvar),
// "Atualizar agora" e o editor dos grupos de substâncias.
import { $, el, api, fmtInt, fmtData, fmtHora, mostrarAviso, tipoAviso } from './comum.js';
import { estado, ouvir, emitir } from './estado.js';
import { criarMulti } from './multi.js';
import { carregarBuscas } from './pesquisa.js';

const AVISOS_HORARIO = 'cfg-horario-avisos';
const AVISOS_GRUPOS = 'cfg-grupos-avisos';
const NOME_TAREFA = 'ProspeccaoANM-Atualizar';

const st = {
  salvandoHorario: false, pedindoAtualizacao: false,
  grupos: null,        // [{id, nome, multi}] em edição
  salvos: null,        // {Nome: [nomes]} como estão no app
  substancias: null,   // nomes da base (null sem base)
  semGrupo: null,      // nomes da base fora de qualquer grupo (null sem base)
  novos: null,         // desses, os que apareceram na base desde a referência (null sem base)
  dispensando: false,
  alterado: false, salvandoGrupos: false, carregado: false, proximoId: 1,
};

// ================================================================== atualização diária
function desenharAtualizacao() {
  const s = estado.status;
  const linhas = [];
  if (!s) {
    linhas.push('Carregando…');
  } else {
    linhas.push(s.ultima_ok
      ? `Última base boa: ${fmtData(s.ultima_ok)} às ${fmtHora(s.ultima_ok)}.`
      : 'A base da ANM ainda não foi baixada.');
    if (s.atualizando) linhas.push('Atualizando agora… (leva alguns minutos; o app continua usando a base atual)');
    else if (s.proxima) linhas.push(`Próxima atualização: ${fmtData(s.proxima)} às ${fmtHora(s.proxima)}.`);
    if (s.tarefa_agendada === false) {
      linhas.push(el('span', { class: 'cfg-erro' }, `A atualização diária não está agendada: a tarefa “${NOME_TAREFA}” não existe `
        + 'no Agendador de Tarefas do Windows. Para criá-la, escolha o horário abaixo e clique em “Salvar horário”.'));
    }
    if (s.erro) linhas.push(el('span', { class: 'cfg-erro' }, `A última tentativa (${fmtData(s.ultima_tentativa)} às ${fmtHora(s.ultima_tentativa)}) falhou: ${s.erro}`));
    if (s.erro_recalculo) linhas.push(el('span', { class: 'cfg-erro' }, s.erro_recalculo));
    const avisos = s.avisos || [];
    if (avisos.length) {
      // agrupados por assunto, para não confundir, por exemplo, situação desconhecida com data ilegível
      const grupos = new Map();
      for (const a of avisos) {
        const tipo = tipoAviso(a);
        if (!grupos.has(tipo)) grupos.set(tipo, []);
        grupos.get(tipo).push(a);
      }
      const abrir = grupos.has('Situação de título desconhecida') || grupos.has('Buscas salvas');
      linhas.push(el('details', { class: 'cfg-avisos', open: abrir },
        el('summary', {}, `${fmtInt(avisos.length)} aviso${avisos.length === 1 ? '' : 's'} da última atualização`),
        el('ul', {}, [...grupos].flatMap(([tipo, itens]) => itens.map((a) =>
          el('li', {}, el('span', { class: `tag ${tipo === 'Outro aviso' ? 's' : 'y'} tipo` }, tipo), a))))));
    }
  }
  $('cfg-status').replaceChildren(...linhas.map((l) => el('div', {}, l)));
  const b = $('cfg-atualizar');
  b.disabled = !s || s.atualizando || st.pedindoAtualizacao;
  b.textContent = s?.atualizando ? 'Atualizando…' : 'Atualizar agora';
  const campo = $('cfg-horario');
  if (s && !campo.dataset.mexido && !st.salvandoHorario) campo.value = s.horario_atualizacao || '07:00';
}

async function salvarHorario(ev) {
  ev.preventDefault();
  const campo = $('cfg-horario');
  const valor = campo.value.trim();
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(valor)) {
    mostrarAviso('erro', 'Horário inválido: use HH:MM, por exemplo 07:00.', 8000, AVISOS_HORARIO);
    return;
  }
  st.salvandoHorario = true;
  $('cfg-salvar-horario').disabled = true;
  const prog = mostrarAviso('progresso', `Registrando a tarefa “${NOME_TAREFA}” no Agendador de Tarefas do Windows…`, 0, AVISOS_HORARIO);
  try {
    const r = await api.put('/api/config', { horario_atualizacao: valor });
    prog.fechar();
    delete campo.dataset.mexido;
    mostrarAviso('info', `Horário salvo: a base da ANM será atualizada todo dia às ${r.horario_atualizacao}.`, 10000, AVISOS_HORARIO);
  } catch (e) {
    prog.fechar();
    mostrarAviso('erro', e.message, 0, AVISOS_HORARIO);
  }
  st.salvandoHorario = false;
  $('cfg-salvar-horario').disabled = false;
  emitir('pedir-status');
}

async function atualizarAgora() {
  st.pedindoAtualizacao = true;
  desenharAtualizacao();
  try {
    await api.post('/api/atualizar', {});
    mostrarAviso('info', 'Atualização iniciada. Ela baixa os arquivos da ANM e leva alguns minutos; o app continua usando a base atual até terminar.', 10000, AVISOS_HORARIO);
  } catch (e) {
    mostrarAviso('erro', e.message, 10000, AVISOS_HORARIO);
  }
  st.pedindoAtualizacao = false;
  emitir('pedir-status');
}

// ================================================================== grupos de substâncias
function opcoesSubstancias() {
  // cada nome mostra em que grupo está (pelo que está salvo), para evitar duplicar sem querer
  const grupoDe = new Map();
  for (const [g, nomes] of Object.entries(st.salvos || {})) for (const n of nomes) if (!grupoDe.has(n)) grupoDe.set(n, g);
  const novos = new Set(st.novos || []);
  return (st.substancias || []).map((s) => ({ valor: s, rotulo: s,
    tipo: grupoDe.has(s) ? `em ${grupoDe.get(s)}` : novos.has(s) ? 'novo, sem grupo' : 'sem grupo' }));
}

function novoGrupo(nome, nomes) {
  const g = { id: st.proximoId++, nome, caixa: el('div'), contador: el('span', { class: 'note' }) };
  g.multi = criarMulti(g.caixa, { placeholder: st.substancias ? '+ adicionar nome da ANM' : 'a lista aparece quando a base for baixada' });
  g.multi.definirOpcoes(opcoesSubstancias());
  g.multi.definirValores(nomes);
  g.multi.habilitar(!!st.substancias, st.substancias ? null : 'a lista aparece quando a base for baixada');
  const contar = () => { const n = g.multi.valores().length; g.contador.textContent = `${fmtInt(n)} nome${n === 1 ? '' : 's'}`; };
  contar();
  g.multi.aoMudar(() => { contar(); marcarAlterado(); });
  return g;
}

function fecharConfirmacao() {
  $('cfg-grupos-confirma').replaceChildren();
  $('cfg-grupos-confirma').classList.add('hidden');
}

function marcarAlterado() {
  st.alterado = true;
  fecharConfirmacao();  // a confirmação era sobre os grupos de antes desta edição
  desenharBotoesGrupos();
}

function desenharBotoesGrupos() {
  $('cfg-grupos-salvar').disabled = !st.grupos || !st.alterado || st.salvandoGrupos;
  $('cfg-grupos-desfazer').disabled = !st.grupos || !st.alterado || st.salvandoGrupos;
  $('cfg-grupos-novo').disabled = !st.grupos || st.salvandoGrupos;
  $('cfg-grupos-estado').textContent = st.salvandoGrupos ? 'Salvando…' : st.alterado ? 'Há alterações não salvas.' : '';
}

function desenharAvisoSemGrupo() {
  const caixa = $('cfg-sem-grupo');
  if (st.substancias === null) {
    caixa.replaceChildren(el('div', { class: 'note' }, 'A lista de nomes de substância da ANM aparece depois que a base for baixada.'));
    return;
  }
  const sem = st.semGrupo || [];
  const novos = st.novos || [];
  const ehNovo = new Set(novos);
  const partes = [];
  if (novos.length) {
    // aviso da spec 3a: nomes que apareceram na base desde a referência e não estão em nenhum grupo
    partes.push(el('div', { class: 'aviso alerta', role: 'status' }, el('div', {},
      el('b', {}, novos.length === 1
        ? '⚠ Apareceu na base da ANM 1 nome novo de substância que não está em nenhum grupo:'
        : `⚠ Apareceram na base da ANM ${fmtInt(novos.length)} nomes novos de substância que não estão em nenhum grupo:`),
      el('div', { class: 'cfg-nomes' }, novos.map((n) => el('span', { class: 'chip-resumo novo' }, n))),
      el('div', { class: 'note', style: 'margin-top:6px' },
        'Eles aparecem na Pesquisa pelo nome exato, mas não entram na busca por grupo. Se algum for de um grupo, adicione-o abaixo e salve.'),
      el('button', { class: 'btn alt mini', style: 'margin-top:6px', disabled: st.dispensando, onclick: () => dispensarNovos(novos) },
        'Já vi, dispensar este aviso'))));
  }
  if (!sem.length) {
    partes.push(el('div', { class: 'note' }, `Todos os ${fmtInt(st.substancias.length)} nomes de substância da base estão em algum grupo.`));
  } else {
    partes.push(el('details', { class: 'cfg-sem-grupo-todos' },
      el('summary', {}, `${fmtInt(sem.length)} ${sem.length === 1 ? 'nome da base está' : 'nomes da base estão'} fora de qualquer grupo (ver todos)`),
      el('div', { class: 'cfg-nomes' }, sem.map((n) => el('span',
        { class: ehNovo.has(n) ? 'chip-resumo novo' : 'chip-resumo', title: ehNovo.has(n) ? 'nome novo' : null }, n)))));
  }
  caixa.replaceChildren(...partes);
}

async function dispensarNovos(nomes) {
  st.dispensando = true;
  desenharAvisoSemGrupo();
  try {
    const r = await api.post('/api/substancias/vistas', { nomes });
    st.novos = r.substancias_novas_sem_grupo;
    emitir('novos-sem-grupo', st.novos || []);
  } catch (e) {
    mostrarAviso('erro', `Não foi possível dispensar o aviso: ${e.message}`, 0, AVISOS_GRUPOS);
  }
  st.dispensando = false;
  desenharAvisoSemGrupo();
  for (const g of st.grupos || []) g.multi.definirOpcoes(opcoesSubstancias());
}

function desenharGrupos() {
  const lista = $('cfg-grupos-lista');
  if (!st.grupos) {
    lista.replaceChildren(el('div', { class: 'note' }, 'Carregando os grupos…'));
    desenharBotoesGrupos();
    return;
  }
  if (!st.grupos.length) lista.replaceChildren(el('div', { class: 'note' }, 'Nenhum grupo. Use “+ Novo grupo”.'));
  else {
    lista.replaceChildren(...st.grupos.map((g) => {
      const nome = el('input', {
        type: 'text', maxlength: '100', value: g.nome, placeholder: 'Nome do grupo', 'aria-label': 'Nome do grupo',
        oninput: (ev) => { g.nome = ev.target.value; marcarAlterado(); },
      });
      return el('div', { class: 'cfg-grupo' },
        el('div', { class: 'cfg-grupo-topo' }, nome, g.contador,
          el('button', { class: 'link', title: 'Remover este grupo (só vale depois de “Salvar grupos”)',
            onclick: () => { st.grupos = st.grupos.filter((x) => x !== g); marcarAlterado(); desenharGrupos(); } }, 'remover grupo')),
        g.caixa);
    }));
  }
  desenharBotoesGrupos();
}

function aplicarRespostaGrupos(r) {
  st.salvos = r.grupos || {};
  st.substancias = r.substancias;
  st.semGrupo = r.substancias_sem_grupo;
  st.novos = r.substancias_novas_sem_grupo ?? null;
  emitir('novos-sem-grupo', st.novos || []);
  st.grupos = Object.entries(st.salvos).map(([nome, nomes]) => novoGrupo(nome, nomes));
  st.alterado = false;
  fecharConfirmacao();
  desenharAvisoSemGrupo();
  desenharGrupos();
}

async function carregarGrupos() {
  try {
    aplicarRespostaGrupos(await api.get('/api/grupos'));
    st.carregado = true;
  } catch (e) {
    $('cfg-grupos-lista').replaceChildren(el('div', { class: 'aviso erro' }, `Não foi possível carregar os grupos: ${e.message}`));
  }
}

function validarGrupos() {
  const vistos = new Set();
  const grupos = {};
  for (const g of st.grupos) {
    const nome = g.nome.trim();
    if (!nome) return { erro: 'Todo grupo precisa de um nome.' };
    const chave = nome.toLowerCase();
    if (vistos.has(chave)) return { erro: `O nome de grupo “${nome}” está repetido.` };
    vistos.add(chave);
    grupos[nome] = g.multi.valores();
  }
  return { grupos };
}

/** Buscas salvas que usam um grupo que vai deixar de existir (removido ou renomeado): [[grupo, [nomes]]]. */
function gruposSumindoEmUso(grupos) {
  const resultado = [];
  for (const g of Object.keys(st.salvos || {})) {
    if (g in grupos) continue;
    if (!estado.buscasCarregadas) {  // a lista nunca foi lida: não dá para saber quem usa o grupo
      resultado.push([g, null]);
      continue;
    }
    const usam = estado.buscas.filter((b) => (b.filtros?.substancias || []).includes(`grupo:${g}`)).map((b) => b.nome);
    if (usam.length) resultado.push([g, usam]);
  }
  return resultado;
}

function confirmarGruposSumindo(sumindo, grupos) {
  const caixa = $('cfg-grupos-confirma');
  const fechar = () => { caixa.replaceChildren(); caixa.classList.add('hidden'); };
  caixa.replaceChildren(
    el('div', {}, el('b', {}, 'Atenção: '),
      sumindo.map(([g, usam]) => el('div', {}, usam
        ? `O grupo “${g}” deixa de existir, mas é usado ${usam.length === 1 ? 'pela busca salva' : 'pelas buscas salvas'} ${usam.map((n) => `“${n}”`).join(', ')}.`
        : `O grupo “${g}” deixa de existir, e não foi possível conferir se alguma busca salva o usa (a lista de buscas salvas não pôde ser lida).`)),
      'Nessas buscas o grupo não vai mais encontrar nenhum processo (renomear um grupo também conta). Se for só uma troca de nome, edite as buscas depois.'),
    el('div', { class: 'cfg-confirma-botoes' },
      el('button', { class: 'btn perigo mini', onclick: () => { fechar(); enviarGrupos(grupos); } }, 'Salvar assim mesmo'),
      el('button', { class: 'btn alt mini', onclick: fechar }, 'Cancelar')));
  caixa.classList.remove('hidden');
  caixa.scrollIntoView({ block: 'nearest' });
}

async function salvarGrupos() {
  const { erro, grupos } = validarGrupos();
  if (erro) { mostrarAviso('erro', erro, 8000, AVISOS_GRUPOS); return; }
  const sumindo = gruposSumindoEmUso(grupos);
  if (sumindo.length) { confirmarGruposSumindo(sumindo, grupos); return; }
  await enviarGrupos(grupos);
}

async function enviarGrupos(grupos) {
  st.salvandoGrupos = true;
  desenharBotoesGrupos();
  try {
    const r = await api.put('/api/grupos', { grupos });
    aplicarRespostaGrupos(r);
    const n = (r.buscas_recomecadas || []).length;
    const nomes = (r.buscas_recomecadas || []).map((id) => estado.buscas.find((b) => b.id === id)?.nome || `Busca ${id}`);
    mostrarAviso('info', n
      ? `Grupos salvos. ${n === 1 ? 'A busca salva' : 'As buscas salvas'} ${nomes.map((x) => `“${x}”`).join(', ')} ${n === 1 ? 'usa' : 'usam'} um grupo alterado: o histórico de mudanças recomeçou hoje.`
      : 'Grupos salvos.', 12000, AVISOS_GRUPOS);
    if (r.aviso) mostrarAviso('erro', r.aviso, 0, AVISOS_GRUPOS);
    emitir('grupos-salvos');   // app.js recarrega as opções dos filtros
    await carregarBuscas();
  } catch (e) {
    mostrarAviso('erro', `Os grupos não foram salvos: ${e.message}`, 0, AVISOS_GRUPOS);
  }
  st.salvandoGrupos = false;
  desenharBotoesGrupos();
}

// ================================================================== início
export function iniciarConfiguracoes() {
  $('cfg-horario-form').addEventListener('submit', salvarHorario);
  $('cfg-horario').addEventListener('input', (ev) => { ev.target.dataset.mexido = '1'; });
  $('cfg-atualizar').addEventListener('click', atualizarAgora);
  $('cfg-grupos-novo').addEventListener('click', () => {
    st.grupos.push(novoGrupo('', []));
    marcarAlterado();
    desenharGrupos();
    const campos = $('cfg-grupos-lista').querySelectorAll('.cfg-grupo-topo input');
    campos[campos.length - 1]?.focus();
  });
  $('cfg-grupos-salvar').addEventListener('click', salvarGrupos);
  $('cfg-grupos-desfazer').addEventListener('click', () => carregarGrupos());

  ouvir('status', desenharAtualizacao);
  // abre a tela: recarrega os grupos, a menos que haja edição em andamento
  ouvir('aba', (aba) => { if (aba === 'config' && !st.alterado) carregarGrupos(); });
  // base nova pode trazer nomes novos de substância
  ouvir('base-nova', () => { if (!st.alterado) carregarGrupos(); });
  desenharAtualizacao();
  desenharGrupos();
  if (estado.aba === 'config') carregarGrupos();
}
