// Exportações Excel e KMZ (usadas pela Pesquisa e, depois, pelo Mapa).
// O arquivo é gerado no servidor; aqui só mostramos o progresso, o erro da API e baixamos o resultado.
import { api, fmtInt, mostrarAviso } from './comum.js';
import { estado, emitir } from './estado.js';

let ocupado = false;
export const exportando = () => ocupado;

async function exportar(tipo, { processos, n, ordem }, onde) {
  if (ocupado) {
    mostrarAviso('info', 'Aguarde: outra exportação ainda está sendo gerada.', 5000, onde);
    return;
  }
  ocupado = true;
  emitir('exportacao', true);
  const nome = tipo === 'excel' ? 'o Excel' : 'o KMZ';
  const qtd = `${fmtInt(n)} processo${n === 1 ? '' : 's'}`;
  const dica = tipo === 'excel' && n > 10000 ? ' Arquivos grandes levam até 1 minuto.' : '';
  const aviso = mostrarAviso('progresso', `Gerando ${nome} com ${qtd}…${dica}`, 0, onde);
  const inicio = Date.now();
  const relogio = setInterval(() => {
    aviso.texto(`Gerando ${nome} com ${qtd}… ${Math.round((Date.now() - inicio) / 1000)} s.${dica}`);
  }, 1000);
  try {
    const corpo = { filtros: estado.filtros, obra: estado.obra, processos, ordem: ordem || null };
    if (tipo === 'excel') corpo.colunas = estado.colunas;
    const arq = await api.baixar(`/api/exportar/${tipo}`, corpo, `prospeccao.${tipo === 'excel' ? 'xlsx' : 'kmz'}`);
    aviso.fechar();
    mostrarAviso('info', `Arquivo ${arq} baixado (${qtd}).`, 8000, onde);
  } catch (e) {
    aviso.fechar();
    mostrarAviso('erro', e.message, 0, onde);
  } finally {
    clearInterval(relogio);
    ocupado = false;
    emitir('exportacao', false);
  }
}

/** sel = {processos: [..] | null (todos os resultados), n, ordem} */
export const baixarExcel = (sel, onde) => exportar('excel', sel, onde);

/** KMZ de uma lista de processos (ou null = todos); o servidor recusa mais de 5.000. */
export function baixarKmz(processos, sel = {}, onde) {
  const n = sel.n ?? (processos ? processos.length : 0);
  return exportar('kmz', { processos, n, ordem: sel.ordem }, onde);
}
