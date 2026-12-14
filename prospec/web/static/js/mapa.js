// Aba Mapa / Raio da obra: local da obra (endereço, coordenadas, clique ou arraste), régua de raio,
// polígonos coloridos pelo selo, lista lateral por distância e Excel/KMZ/Salvar busca.
//
// Regras:
// - Os filtros são os da Pesquisa (estado compartilhado); a obra é definida aqui com definirCriterios.
//   Mover a obra ou o raio sai da busca salva (definirCriterios zera `busca`).
// - Os pedidos mandam sempre filtros + obra explícitos (nunca busca_id): com busca_id o servidor
//   trocaria uma obra null pela salva.
// - Dado da ANM entra no DOM só como texto (el()/textContent), inclusive nos balões.
// - Resposta velha não sobrescreve a nova (contadores de pedido); enquanto carrega, nada é exportável.
// - O endereço só vai ao Nominatim quando o usuário manda buscar (botão ou Enter).
import { $, el, api, fmtInt, fmtArea, fmtKm, fmtProcesso, tagSelo, mostrarAviso } from './comum.js';
import { estado, ouvir, definirCriterios, mostrarAba, resumoFiltros } from './estado.js';
import { abrirDetalhes } from './detalhes.js';
import { baixarExcel, baixarKmz, exportando } from './exportar.js';
import { abrirFormSalvar } from './pesquisa.js';

// Leaflet 1.9.4, versão fixa, com SRI (carregado só quando a aba abre)
const LEAFLET_CSS = { href: 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css', integrity: 'sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=' };
const LEAFLET_JS = { src: 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js', integrity: 'sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=' };

const ATRASO_RAIO_MS = 400;
const ATRASO_CLIQUE_MS = 250;
const POR_PAGINA_LISTA = 200;
const RAIO_INICIAL_KM = 30;
const CENTRO_BRASIL = [-15.8, -47.9];
const AVISOS = 'mapa-avisos';
const COR_SELO = { 'Válido': '#1c7c3c', 'Sem vencimento': '#d99a00', 'Vencido': '#c0392b', 'Sem título': '#6b7b88' };

const st = {
  mapa: null, marcador: null, circulo: null, areas: null, porProcesso: new Map(),
  raio: RAIO_INICIAL_KM,
  sujo: true,              // critérios mudaram desde o último carregamento (recarrega ao abrir a aba)
  enquadrar: true,         // centralizar o mapa na obra quando a aba estiver visível
  origemMapa: false,       // a mudança de obra veio do próprio mapa (clique/arraste/régua): não reenquadra
  ultimaObra: null,        // "lat|lon|raio" da última obra vista
  seqLista: 0, seqGeo: 0, seqEnd: 0,
  carregandoLista: false, carregandoGeo: false, carregandoMais: false,
  mexendo: false,          // arrastando o marcador ou com a régua esperando os 400 ms
  lista: null,             // {total, linhas} dos critérios atuais
  erroLista: null, erroGeo: null,
  geo: null,               // {total, truncado, n}
  timerRaio: null,
  popupFechadoEm: 0,
  timerClique: null,
  semLeaflet: false,
};

// ------------------------------------------------------------------ Leaflet sob demanda
let carregandoLeaflet = null;
function carregarLeaflet() {
  if (window.L) return Promise.resolve(true);
  if (!carregandoLeaflet) {
    const tag = (nome, attrs) => new Promise((ok, falha) => {
      const e = document.createElement(nome);
      Object.assign(e, attrs);
      e.crossOrigin = '';
      e.onload = ok;
      e.onerror = falha;
      if (nome === 'link') document.head.insertBefore(e, $('estilo-app'));  // o style.css do app vem depois
      else document.head.append(e);
    });
    carregandoLeaflet = Promise.all([tag('link', { rel: 'stylesheet', ...LEAFLET_CSS }), tag('script', LEAFLET_JS)])
      .then(() => Boolean(window.L), () => false)
      .then((ok) => { if (!ok) carregandoLeaflet = null; return ok; });
  }
  return carregandoLeaflet;
}

function mostrarSemLeaflet() {
  st.semLeaflet = true;
  $('m-mapa').replaceChildren(el('div', { class: 'aviso erro mapa-falhou' },
    el('span', {}, 'Não foi possível carregar o mapa (é preciso internet para o mapa de fundo). ',
      'A lista ao lado e a Pesquisa continuam funcionando.'),
    el('button', { class: 'link', onclick: () => abrirAba() }, 'tentar de novo')));
}

function criarMapa() {
  const L = window.L;
  $('m-mapa').replaceChildren();
  st.semLeaflet = false;
  const mapa = L.map('m-mapa', { preferCanvas: true }).setView(CENTRO_BRASIL, 4);
  const osm = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">Colaboradores do OpenStreetMap</a>',
  });
  const esri = (servico, opcoes) => L.tileLayer(
    `https://server.arcgisonline.com/ArcGIS/rest/services/${servico}/MapServer/tile/{z}/{y}/{x}`,
    { maxZoom: 19, maxNativeZoom: 18, ...opcoes });
  // Satélite = imagem + camadas transparentes por cima (estradas; divisas e nomes de lugares).
  const satelite = L.layerGroup([
    esri('World_Imagery', {
      attribution: 'Imagens &copy; Esri — Fonte: Esri, Maxar, Earthstar Geographics e a comunidade de usuários de SIG',
    }),
    esri('Reference/World_Transportation'),
    esri('Reference/World_Boundaries_and_Places'),
  ]);
  osm.addTo(mapa);
  L.control.layers({ 'Mapa': osm, 'Satélite': satelite }, null, { collapsed: false }).addTo(mapa);
  L.control.scale({ imperial: false }).addTo(mapa);

  // O clique que só fecha um balão aberto não move a obra (o balão fecha no "preclick", antes do clique).
  mapa.on('popupclose', () => { st.popupFechadoEm = Date.now(); });
  // O duplo clique (zoom) dispara dois "click" antes do "dblclick": o clique só move a obra depois de
  // ATRASO_CLIQUE_MS sem um duplo clique.
  mapa.on('click', (ev) => {
    clearTimeout(st.timerClique);
    if (Date.now() - st.popupFechadoEm < 400) return;
    st.timerClique = setTimeout(() => moverObra(ev.latlng), ATRASO_CLIQUE_MS);
  });
  mapa.on('dblclick', () => clearTimeout(st.timerClique));
  st.mapa = mapa;
  sincronizarObra();
}

// ------------------------------------------------------------------ obra
const arred = (n) => Math.round(n * 1e6) / 1e6;
const fmtCoord = (n) => n.toFixed(5).replace('.', ',');
const fmtRaio = (n) => String(n).replace('.', ',');

/** Obra movida no próprio mapa (clique, arraste): perde o nome do endereço e não reenquadra. */
function moverObra(latlng) {
  const p = latlng.wrap();
  st.origemMapa = true;
  definirCriterios({ obra: { lat: arred(p.lat), lon: arred(p.lng), raio_km: st.raio } });
}

function chaveObra(o) { return o ? `${o.lat}|${o.lon}|${o.raio_km}` : null; }

/** Marcador, círculo, régua e quadro "Obra" iguais a estado.obra. */
function sincronizarObra() {
  const o = estado.obra;
  if (o) {
    st.raio = o.raio_km;
    $('m-raio').value = String(o.raio_km);
    $('m-raio-valor').textContent = fmtRaio(o.raio_km);
  }
  desenharQuadroObra();
  if (!st.mapa) return;
  const L = window.L;
  if (!o) {
    st.marcador?.remove(); st.circulo?.remove();
    st.marcador = st.circulo = null;
    return;
  }
  const pos = [o.lat, o.lon];
  if (!st.circulo) {
    st.circulo = L.circle(pos, { radius: o.raio_km * 1000, color: '#1f3b4d', weight: 2, fillOpacity: 0.05, interactive: false }).addTo(st.mapa);
  } else {
    st.circulo.setLatLng(pos).setRadius(o.raio_km * 1000);
  }
  if (!st.marcador) {
    st.marcador = L.marker(pos, { draggable: true, autoPan: true, title: 'Obra: arraste para mover', alt: 'Obra' }).addTo(st.mapa);
    st.marcador.on('dragstart', () => { st.mexendo = true; desenharLado(); });
    st.marcador.on('drag', (ev) => st.circulo?.setLatLng(ev.target.getLatLng()));
    st.marcador.on('dragend', (ev) => moverObra(ev.target.getLatLng()));
  } else {
    st.marcador.setLatLng(pos);
  }
}

function enquadrarObra() {
  const o = estado.obra;
  if (!st.mapa || !o) return;
  const L = window.L;
  if (o.raio_km > 0) st.mapa.fitBounds(L.latLng(o.lat, o.lon).toBounds(o.raio_km * 2000), { padding: [20, 20] });
  else st.mapa.setView([o.lat, o.lon], 14);
}

function desenharQuadroObra() {
  const o = estado.obra;
  const caixa = $('m-obra');
  if (!o) { caixa.classList.add('hidden'); caixa.replaceChildren(); return; }
  caixa.replaceChildren(
    el('div', {}, el('b', {}, 'Obra: '), o.nome || 'ponto escolhido no mapa'),
    el('div', { class: 'note' }, `${fmtCoord(o.lat)}; ${fmtCoord(o.lon)}`),
    el('button', { class: 'link', type: 'button', onclick: () => { st.origemMapa = true; definirCriterios({ obra: null }); } }, 'remover obra'));
  caixa.classList.remove('hidden');
}

// ------------------------------------------------------------------ endereço / coordenadas
async function buscarEndereco(ev) {
  ev.preventDefault();
  const q = $('m-endereco').value.trim();
  const res = $('m-geo-res');
  if (!q) { res.replaceChildren(el('div', { class: 'erro-campo' }, 'Digite um endereço, uma cidade ou as coordenadas.')); return; }
  const meu = ++st.seqEnd;
  const botao = $('m-geo-buscar');
  botao.disabled = true;
  botao.textContent = 'Buscando…';
  res.replaceChildren();
  try {
    const achados = await api.get(`/api/geocodificar?q=${encodeURIComponent(q)}`);
    if (meu !== st.seqEnd) return;
    if (!achados.length) {
      res.replaceChildren(el('div', { class: 'erro-campo' }, 'Nenhum endereço encontrado. Tente com a cidade e a UF, ou cole as coordenadas.'));
    } else if (achados.length === 1) {
      escolherEndereco(achados[0], q);
    } else {
      res.replaceChildren(el('div', { class: 'note' }, 'Escolha o local:'),
        el('div', { class: 'geo-opcoes' }, achados.map((a) => el('button', {
          type: 'button', class: 'geo-opcao', onclick: () => escolherEndereco(a, q),
        }, a.nome))));
    }
  } catch (e) {
    if (meu !== st.seqEnd) return;
    res.replaceChildren(el('div', { class: 'erro-campo' }, e.message));
  } finally {
    if (meu === st.seqEnd) { botao.disabled = false; botao.textContent = 'Buscar'; }
  }
}

function escolherEndereco(a, q) {
  $('m-geo-res').replaceChildren();
  // coordenadas coladas voltam com o próprio texto como nome: aí não há endereço para guardar
  const nome = a.nome && a.nome !== q ? String(a.nome).slice(0, 200) : null;
  st.origemMapa = false;
  definirCriterios({ obra: { lat: arred(a.lat), lon: arred(a.lon), raio_km: st.raio, ...(nome ? { nome } : {}) } });
}

// ------------------------------------------------------------------ régua do raio
function aoMexerNoRaio() {
  st.raio = Number($('m-raio').value);
  $('m-raio-valor').textContent = fmtRaio(st.raio);
  st.circulo?.setRadius(st.raio * 1000);
  clearTimeout(st.timerRaio);
  if (!estado.obra) return;
  st.mexendo = true;   // lista e exportação esperam o raio novo
  desenharLado();
  st.timerRaio = setTimeout(() => {
    st.origemMapa = true;
    definirCriterios({ obra: { ...estado.obra, raio_km: st.raio } });
  }, ATRASO_RAIO_MS);
}

// ------------------------------------------------------------------ carregamento
async function carregar() {
  st.sujo = false;
  const meuLista = ++st.seqLista;
  const meuGeo = ++st.seqGeo;
  st.lista = null; st.erroLista = null; st.geo = null; st.erroGeo = null; st.carregandoMais = false;
  const obra = estado.obra;
  if (!obra) {
    st.carregandoLista = st.carregandoGeo = false;
    limparAreas();
    desenharTudo();
    return;
  }
  const corpo = { filtros: estado.filtros, obra };
  st.carregandoLista = true;
  st.carregandoGeo = Boolean(st.mapa);
  desenharTudo();

  // Primeiro a lista (rápida); o GeoJSON vem depois e reaproveita o resultado guardado no servidor.
  try {
    const r = await api.post('/api/pesquisar', { ...corpo, pagina: 1, por_pagina: POR_PAGINA_LISTA });
    if (meuLista !== st.seqLista) return;
    st.lista = { total: r.total, linhas: r.linhas };
  } catch (e) {
    if (meuLista !== st.seqLista) return;
    st.erroLista = e.message;
  }
  st.carregandoLista = false;
  desenharLado();

  if (!st.mapa || meuGeo !== st.seqGeo) return;
  try {
    const g = await api.post('/api/geojson', corpo);
    if (meuGeo !== st.seqGeo) return;
    desenharAreas(g);
    st.geo = { total: g.total, truncado: g.truncado, n: g.features.length };
  } catch (e) {
    if (meuGeo !== st.seqGeo) return;
    limparAreas();
    st.erroGeo = e.message;
  }
  st.carregandoGeo = false;
  desenharAvisoMapa();
}

async function carregarMais() {
  if (!st.lista || st.carregandoMais) return;
  const meu = st.seqLista;
  st.carregandoMais = true;
  desenharLista();
  try {
    const pagina = Math.floor(st.lista.linhas.length / POR_PAGINA_LISTA) + 1;
    const r = await api.post('/api/pesquisar', { filtros: estado.filtros, obra: estado.obra, pagina, por_pagina: POR_PAGINA_LISTA });
    if (meu !== st.seqLista) return;
    st.lista.linhas.push(...r.linhas);
    st.lista.total = r.total;
  } catch (e) {
    if (meu !== st.seqLista) return;
    mostrarAviso('erro', e.message, 0, AVISOS);
  }
  st.carregandoMais = false;
  desenharLista();
}

// ------------------------------------------------------------------ polígonos e balão
function limparAreas() {
  st.areas?.remove();
  st.areas = null;
  st.porProcesso.clear();
}

/** "NOME A; NOME B" + "doc A; doc B" -> "NOME A (doc A); NOME B (doc B)". */
function textoArrendatario(p) {
  if (!p.arrendatario) return null;
  const nomes = String(p.arrendatario).split('; ');
  const docs = p.arrendatario_doc ? String(p.arrendatario_doc).split('; ') : [];
  if (docs.length === nomes.length) return nomes.map((n, i) => (docs[i] ? `${n} (${docs[i]})` : n)).join('; ');
  return p.arrendatario_doc ? `${p.arrendatario} (${p.arrendatario_doc})` : p.arrendatario;
}

/** Balão da área (sem distância, por pedido do usuário). Só nós de texto. */
function montarBalao(p) {
  const dados = [
    ['Fase', p.fase], ['Substância', p.substancias],
    ['Área', p.area_ha === null || p.area_ha === undefined ? null : `${fmtArea(p.area_ha)} ha`],
    ['Titular', p.titular], ['CPF/CNPJ', p.titular_doc], ['Arrendatário (CPF/CNPJ)', textoArrendatario(p)],
  ].filter(([, v]) => v !== null && v !== undefined && v !== '');
  return el('div', { class: 'balao' },
    el('div', { class: 'balao-topo' }, el('b', {}, fmtProcesso(p.processo)), ' ', tagSelo(p.selo)),
    el('dl', {}, dados.map(([k, v]) => [el('dt', {}, k), el('dd', {}, v)])),
    el('div', { class: 'balao-acoes' },
      el('button', { class: 'link', type: 'button', title: 'Baixar o KMZ deste processo', onclick: () => baixarKmz([p.processo], {}, AVISOS) }, '⬇ KMZ'),
      ' · ',
      el('button', { class: 'link', type: 'button', onclick: () => abrirDetalhes(p.processo) }, 'detalhes')));
}

function desenharAreas(g) {
  limparAreas();
  const L = window.L;
  st.areas = L.geoJSON(g, {
    bubblingMouseEvents: false,  // clicar numa área abre o balão e não move a obra
    style: (f) => {
      const cor = COR_SELO[f.properties.selo] || COR_SELO['Sem título'];
      return { color: cor, weight: 1.5, fillColor: cor, fillOpacity: 0.3 };
    },
    onEachFeature: (f, camada) => {
      camada.bindPopup(() => montarBalao(f.properties), { maxWidth: 340 });
      st.porProcesso.set(f.properties.processo, camada);
    },
  }).addTo(st.mapa);
}

/** Clique na lista: mostra a área no mapa e abre o balão (sem polígono, abre os detalhes). */
function localizar(processo) {
  const camada = st.porProcesso.get(processo);
  if (!st.mapa || !camada) { abrirDetalhes(processo); return; }
  st.mapa.fitBounds(camada.getBounds(), { maxZoom: 15, padding: [40, 40] });
  camada.openPopup();
}

// ------------------------------------------------------------------ painel lateral
function plural(n, um, varios) { return `${fmtInt(n)} ${n === 1 ? um : varios}`; }

function desenharTudo() {
  desenharLado();
  desenharAvisoMapa();
}

function desenharLado() {
  desenharTitulo();
  desenharLista();
  desenharBotoes();
  desenharBusca();
}

function desenharTitulo() {
  const t = $('m-titulo-lista');
  if (!estado.obra) t.textContent = 'Dentro do raio';
  else if (!st.lista) t.textContent = 'Dentro do raio: pesquisando…';
  else t.textContent = `Dentro do raio: ${plural(st.lista.total, 'processo', 'processos')}`;
}

function desenharLista() {
  const caixa = $('m-lista');
  caixa.classList.toggle('carregando', st.mexendo || st.carregandoLista);
  if (!estado.obra) {
    caixa.replaceChildren(el('div', { class: 'note instrucao' },
      'Defina o local da obra para ver as áreas dentro do raio: digite um endereço ou cole as coordenadas acima, ou clique no mapa.'));
    return;
  }
  if (st.erroLista) { caixa.replaceChildren(el('div', { class: 'aviso erro' }, st.erroLista)); return; }
  if (!st.lista) { caixa.replaceChildren(el('div', { class: 'note' }, 'Pesquisando…')); return; }
  if (!st.lista.linhas.length) {
    caixa.replaceChildren(el('div', { class: 'note instrucao' },
      'Nenhum processo dentro do raio com estes filtros. Aumente o raio ou mude os filtros na Pesquisa.'));
    return;
  }
  const linhas = st.lista.linhas.map((l) => el('tr', {
    title: [l.substancias, l.titular].filter(Boolean).join(' · ') || null,
  },
  el('td', {}, el('button', { class: 'proc', type: 'button', title: 'Mostrar no mapa', onclick: () => localizar(l.processo) }, fmtProcesso(l.processo))),
  el('td', {}, tagSelo(l.selo)),
  el('td', { class: 'num' }, fmtKm(l.distancia_km))));
  const faltam = st.lista.total - st.lista.linhas.length;
  caixa.replaceChildren(el('table', { class: 'lista-raio' }, el('tbody', {}, linhas)));
  if (faltam > 0) {
    caixa.append(el('button', { class: 'btn alt mini mais', type: 'button', disabled: st.carregandoMais, onclick: carregarMais },
      st.carregandoMais ? 'Carregando…' : `Mostrar mais (${fmtInt(faltam)} restantes)`));
  }
}

function desenharBotoes() {
  const pronto = Boolean(estado.obra && st.lista && !st.carregandoLista && !st.mexendo);
  const ocupado = exportando();
  const n = st.lista?.total ?? 0;
  for (const id of ['m-excel', 'm-kmz']) {
    const b = $(id);
    b.disabled = !pronto || ocupado || n === 0;
    b.title = !estado.obra ? 'Defina a obra primeiro'
      : !pronto ? 'Aguarde o resultado'
        : `Exporta os ${fmtInt(n)} processos dentro do raio`;
  }
}

function desenharBusca() {
  const caixa = $('m-busca');
  if (!estado.busca) { caixa.classList.add('hidden'); caixa.replaceChildren(); return; }
  caixa.replaceChildren(el('b', {}, 'Busca salva: '), estado.busca.nome,
    '. Mover a obra ou o raio sai da busca salva.');
  caixa.classList.remove('hidden');
}

/** Resumo dos filtros da Pesquisa (somente leitura aqui). */
function desenharFiltros() {
  $('m-filtros').replaceChildren(...resumoFiltros(estado.filtros).map((t) => el('span', { class: 'chip-resumo' }, t)));
}

function desenharAvisoMapa() {
  const caixa = $('m-aviso-mapa');
  $('m-carregando').classList.toggle('hidden', !(st.mapa && estado.obra && (st.carregandoGeo || st.carregandoLista)));
  let texto = null;
  let erro = false;
  if (!estado.obra) {
    texto = 'Defina o local da obra (endereço ou coordenadas ao lado, ou clique no mapa) para ver as áreas dentro do raio.';
  } else if (st.erroGeo) {
    texto = `As áreas não puderam ser desenhadas: ${st.erroGeo}`;
    erro = true;
  } else if (st.geo?.truncado) {
    texto = `O mapa mostra as ${fmtInt(st.geo.n)} áreas mais próximas da obra, de ${fmtInt(st.geo.total)}. `
      + 'A lista ao lado e a exportação têm todas; diminua o raio ou use os filtros para ver todas no mapa.';
  }
  caixa.classList.toggle('erro', erro);
  caixa.textContent = texto || '';
  caixa.classList.toggle('hidden', !texto || !st.mapa);
}

// ------------------------------------------------------------------ aba
async function abrirAba() {
  if (!st.mapa) {
    const ok = await carregarLeaflet();
    if (estado.aba !== 'mapa') return;
    if (ok && !st.mapa) criarMapa();
    else if (!ok) mostrarSemLeaflet();
  }
  if (st.mapa) {
    st.mapa.invalidateSize();
    if (st.enquadrar) { enquadrarObra(); st.enquadrar = false; }
  }
  if (st.sujo || (st.mapa && estado.obra && !st.areas && !st.carregandoGeo && !st.erroGeo)) carregar();
  else desenharTudo();
}

function aoMudarCriterios() {
  const chave = chaveObra(estado.obra);
  if (chave !== st.ultimaObra && estado.obra && !st.origemMapa) st.enquadrar = true;
  st.ultimaObra = chave;
  st.origemMapa = false;
  st.mexendo = false;
  clearTimeout(st.timerRaio);
  // o formulário "Salvar busca" aberto aqui guardou os filtros de antes: fecha
  if ($('m-salvar-lugar').contains($('form-salvar'))) $('m-salvar-lugar').replaceChildren();
  sincronizarObra();
  desenharFiltros();
  // descarta o que estava a caminho e o resultado antigo (não pode ser exportado com os critérios novos)
  st.seqLista++; st.seqGeo++;
  st.lista = null; st.geo = null; st.erroLista = null; st.erroGeo = null;
  st.carregandoLista = st.carregandoGeo = false;
  if (!estado.obra) limparAreas();
  if (estado.aba === 'mapa') {
    if (st.enquadrar && st.mapa) { enquadrarObra(); st.enquadrar = false; }
    carregar();
  } else {
    st.sujo = true;
    desenharTudo();
  }
}

export function iniciarMapa() {
  $('m-geo-form').addEventListener('submit', buscarEndereco);
  $('m-raio').addEventListener('input', aoMexerNoRaio);
  $('m-editar-filtros').addEventListener('click', () => mostrarAba('pesquisa'));
  $('m-excel').addEventListener('click', () => {
    if (!st.lista) return;
    baixarExcel({ processos: null, n: st.lista.total, ordem: null }, AVISOS);
  });
  $('m-kmz').addEventListener('click', () => {
    if (!st.lista) return;
    baixarKmz(null, { n: st.lista.total, ordem: null }, AVISOS);
  });
  $('m-salvar').addEventListener('click', () => abrirFormSalvar({ filtros: estado.filtros, lugar: $('m-salvar-lugar'), onde: AVISOS }));

  ouvir('criterios', aoMudarCriterios);
  ouvir('aba', (aba) => { if (aba === 'mapa') abrirAba(); });
  ouvir('exportacao', desenharBotoes);
  ouvir('base-nova', () => { if (estado.aba === 'mapa') carregar(); else st.sujo = true; });
  ouvir('resultado-mudou', () => { st.sujo = true; });   // grupos alterados: recarrega ao voltar à aba
  ouvir('busca-renomeada', desenharBusca);

  st.ultimaObra = chaveObra(estado.obra);
  sincronizarObra();
  desenharFiltros();
  desenharTudo();
  if (estado.aba === 'mapa') abrirAba();
}
