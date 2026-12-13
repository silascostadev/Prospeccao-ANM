"""Nomes REAIS dos arquivos e colunas dos dados abertos da ANM.

Verificados nos arquivos baixados em 13/12/2026. As evidências estão em
docs/superpowers/specs/anm-dados-reais.md. O restante do código usa só estas
constantes, nunca nomes digitados à mão.

Convenção: os conjuntos SITUACOES_*, TIPO_RELACAO_* guardam as DESCRIÇÕES das
tabelas de domínio (ex.: SituacaoDocumentoLegal.DSSituacaoDocumentoLegal),
obtidas pela ligação ID -> descrição. Os IDs equivalentes estão no documento.
"""
from __future__ import annotations

import codecs
import re


def _cp1252_ou_latin1(err: UnicodeDecodeError):
    # bytes 0x81, 0x8D, 0x8F, 0x90, 0x9D não existem no cp1252: mantém o byte como latin-1
    return "".join(chr(b) for b in err.object[err.start:err.end]), err.end


codecs.register_error("anm_cp1252_latin1", _cp1252_ou_latin1)


def decodificar_scm(dados: bytes) -> str:
    """Decodifica bytes dos .txt do SCM (cp1252; bytes indefinidos viram latin-1). Nunca falha.

    Como a codificação é de 1 byte por caractere, pode ser aplicada a blocos do arquivo.
    """
    return dados.decode(SCM_ENCODING, errors=SCM_ERRO_DECODIFICACAO)

# =============================================================================
# Fontes
# =============================================================================
URL_SIGMINE = "https://dadosabertos.anm.gov.br/SIGMINE/PROCESSOS_MINERARIOS/BRASIL.zip"
URL_SCM = "https://dadosabertos.anm.gov.br/SCM/microdados/microdados-scm.zip"
ZIP_SIGMINE = "BRASIL.zip"
ZIP_SCM = "microdados-scm.zip"

# =============================================================================
# SIGMINE (shapefile BRASIL.* na raiz do zip, sem subpastas)
# =============================================================================
SIG_ARQ_SHP = "BRASIL.shp"
SIG_ARQUIVOS_OBRIGATORIOS = ("BRASIL.shp", "BRASIL.shx", "BRASIL.dbf", "BRASIL.prj", "BRASIL.cpg")
SIG_CRS = "EPSG:4674"  # SIRGAS 2000 geográfico (graus); a geometria vem com Z (=0) e M
SIG_ENCODING = "UTF-8"  # BRASIL.cpg

COL_SIG_PROCESSO = "PROCESSO"  # "1341/1935": já no formato canônico de normalizar_processo
COL_SIG_DSPROCESSO = "DSProcesso"  # "001.341/1935": igual a SCM DSProcesso (chave de ligação)
COL_SIG_NUMERO = "NUMERO"  # int
COL_SIG_ANO = "ANO"  # int
COL_SIG_AREA_HA = "AREA_HA"  # float (área do polígono; um processo pode ter vários)
COL_SIG_ID = "ID"  # GUID "{...}" do polígono; NÃO é único
COL_SIG_FASE = "FASE"  # texto em MAIÚSCULAS, ex. "CONCESSÃO DE LAVRA"
COL_SIG_ULT_EVENTO = "ULT_EVENTO"  # "<IDEvento> - <DSEvento> EM dd/mm/aaaa"
COL_SIG_NOME = "NOME"  # titular (dado pessoal)
COL_SIG_SUBS = "SUBS"  # UMA substância (a principal); as demais só no SCM
COL_SIG_USO = "USO"
COL_SIG_UF = "UF"
SIG_COLUNAS = (
    COL_SIG_PROCESSO, COL_SIG_NUMERO, COL_SIG_ANO, COL_SIG_AREA_HA, COL_SIG_ID, COL_SIG_FASE,
    COL_SIG_ULT_EVENTO, COL_SIG_NOME, COL_SIG_SUBS, COL_SIG_USO, COL_SIG_UF, COL_SIG_DSPROCESSO,
)
SIG_VALOR_NAO_CADASTRADO = "DADO NÃO CADASTRADO"  # aparece em FASE, SUBS, USO e UF

# =============================================================================
# SCM - formato dos .txt (todos na raiz do zip)
# =============================================================================
# Windows-1252 sem BOM. Há bytes 0x81/0x90 (indefinidos no cp1252) em Pessoa.txt:
# "cp1252" sozinho levanta UnicodeDecodeError -> usar SEMPRE decodificar_scm().
# O read_csv(encoding='latin-1') do DuckDB 2.0.1 RECUSA esses arquivos (bytes 0x80-0x9F):
# transcodificar para UTF-8 em Python (decodificar_scm) antes de carregar.
SCM_ENCODING = "cp1252"
SCM_ERRO_DECODIFICACAO = "anm_cp1252_latin1"  # tratador registrado abaixo
SCM_DELIMITADOR = ";"
SCM_ASPAS = ""  # não há aspas; '"' aparece literal em Municipio.txt -> read_csv(quote='')
SCM_ESCAPE = ""  # read_csv(escape='')
SCM_FIM_DE_LINHA = "\r\n"
SCM_CABECALHO = True
SCM_FORMATO_DATA = "%Y-%m-%d"  # DT* (exceto as duas abaixo); vazio = sem data
SCM_FORMATO_DATA_HORA = "%Y-%m-%d %H:%M:%S"  # Processo.DTProtocolo e Processo.DTPrioridade
SCM_SEPARADOR_DECIMAL = ","  # Processo.QTAreaHA, ex. "1749,74"

# ---- arquivos ---------------------------------------------------------------
SCM_ARQ_PROCESSO = "Processo.txt"
SCM_ARQ_TITULO = "ProcessoTitulo.txt"
SCM_ARQ_EVENTO = "ProcessoEvento.txt"  # eventos de cada processo (~1,1 GB)
SCM_ARQ_PESSOA = "ProcessoPessoa.txt"  # ligação processo <-> pessoa
SCM_ARQ_SUBSTANCIA = "ProcessoSubstancia.txt"
SCM_ARQ_MUNICIPIO = "ProcessoMunicipio.txt"
SCM_ARQ_ASSOCIACAO = "ProcessoAssociacao.txt"
SCM_ARQ_DOCUMENTACAO = "ProcessoDocumentacao.txt"
SCM_ARQ_PROPRIEDADE_SOLO = "ProcessoPropriedadeSolo.txt"
# tabelas de domínio / cadastro
SCM_ARQ_CAD_PESSOA = "Pessoa.txt"
SCM_ARQ_CAD_EVENTO = "Evento.txt"
SCM_ARQ_CAD_SUBSTANCIA = "Substancia.txt"
SCM_ARQ_CAD_MUNICIPIO = "Municipio.txt"
SCM_ARQ_SITUACAO = "SituacaoDocumentoLegal.txt"
SCM_ARQ_TIPO_DOCUMENTO_LEGAL = "TipoDocumentoLegal.txt"
SCM_ARQ_DOCUMENTO_LEGAL = "DocumentoLegal.txt"
SCM_ARQ_FASE = "FaseProcesso.txt"
SCM_ARQ_TIPO_RELACAO = "TipoRelacao.txt"
SCM_ARQ_TIPO_USO = "TipoUsoSubstancia.txt"
SCM_ARQ_TIPO_REQUERIMENTO = "TipoRequerimento.txt"

# ---- chave comum ------------------------------------------------------------
COL_DSPROCESSO = "DSProcesso"  # "831.204/2019" em todas as tabelas Processo*

# ---- Processo.txt -----------------------------------------------------------
COL_PROCESSO_NUMERO = "NRProcesso"
COL_PROCESSO_ANO = "NRAnoProcesso"
COL_PROCESSO_ATIVO = "BTAtivo"  # "S" / "N" (1 linha vazia)
PROCESSO_ATIVO_SIM = "S"
COL_PROCESSO_NUP = "NRNUP"
COL_PROCESSO_TIPO_REQUERIMENTO_ID = "IDTipoRequerimento"
COL_PROCESSO_FASE_ID = "IDFaseProcesso"  # -> FaseProcesso.IDFaseProcesso
COL_PROCESSO_DT_PROTOCOLO = "DTProtocolo"  # data-hora
COL_PROCESSO_DT_PRIORIDADE = "DTPrioridade"  # data-hora
COL_PROCESSO_AREA_HA = "QTAreaHA"  # vírgula decimal

# ---- ProcessoTitulo.txt -----------------------------------------------------
COL_TITULO_NUMERO = "NRTitulo"
COL_TITULO_DOCUMENTO_ID = "IDDocumentoLegal"  # -> DocumentoLegal (descrição do título)
COL_TITULO_TIPO_ID = "IDTipoDocumentoLegal"  # -> TipoDocumentoLegal (tipo do título)
COL_TITULO_SITUACAO = "IDSituacaoDocumentoLegal"  # -> SituacaoDocumentoLegal (ID, não texto)
COL_TITULO_DATA_PUBLICACAO = "DTPublicacao"  # sempre preenchida
COL_TITULO_VENCIMENTO = "DTVencimento"  # data ou vazio; NÃO existe o texto "Indeterminado"

# ---- ProcessoEvento.txt / Evento.txt ----------------------------------------
COL_EVENTO_ID = "IDEvento"  # em ProcessoEvento e em Evento
COL_EVENTO_DATA = "DTEvento"
COL_EVENTO_OBSERVACAO = "OBEvento"
COL_EVENTO_PUBLICACAO_DOU = "DSPublicacaoDOU"  # texto do D.O.U.; preenchido desde 2008
COL_EVENTO_DESCRICAO = "DSEvento"  # SÓ em Evento.txt (ligar por IDEvento)

# ---- ProcessoPessoa.txt / Pessoa.txt / TipoRelacao.txt -----------------------
COL_PP_PESSOA_ID = "IDPessoa"
COL_PP_TIPO_RELACAO = "IDTipoRelacao"  # -> TipoRelacao.IDTipoRelacao
COL_PP_INICIO_VIGENCIA = "DTInicioVigencia"
COL_PP_FIM_VIGENCIA = "DTFimVigencia"  # vigente: início vazio ou <= hoje E fim vazio ou >= hoje
COL_PP_PRAZO_ARRENDAMENTO = "DTPrazoArrendamento"
COL_PESSOA_ID = "IDPessoa"
COL_PESSOA_DOC = "NRCPFCNPJ"  # CNPJ: 14 dígitos; CPF: mascarado pela ANM "***999999**"
COL_PESSOA_TIPO = "TPPessoa"  # "F" / "J"
COL_PESSOA_NOME = "NMPessoa"
COL_TIPO_RELACAO_ID = "IDTipoRelacao"
COL_TIPO_RELACAO_DESCRICAO = "DSTipoRelacao"

# ---- ProcessoSubstancia.txt / Substancia.txt / TipoUsoSubstancia.txt --------
COL_PS_SUBSTANCIA_ID = "IDSubstancia"
COL_PS_USO_ID = "IDTipoUsoSubstancia"
COL_PS_MOTIVO_ENCERRAMENTO_ID = "IDMotivoEncerramentoSubstancia"
COL_PS_INICIO_VIGENCIA = "DTInicioVigencia"
COL_PS_FIM_VIGENCIA = "DTFimVigencia"  # vigente: início vazio ou <= hoje E fim vazio ou >= hoje
COL_SUBSTANCIA_ID = "IDSubstancia"
COL_SUBSTANCIA_NOME = "NMSubstancia"  # há nomes repetidos com IDs diferentes
COL_USO_ID = "IDTipoUsoSubstancia"
COL_USO_DESCRICAO = "DSTipoUsoSubstancia"

# ---- ProcessoMunicipio.txt / Municipio.txt ----------------------------------
COL_PM_MUNICIPIO_ID = "IDMunicipio"
COL_MUNICIPIO_ID = "IDMunicipio"  # código IBGE de 7 dígitos
COL_MUNICIPIO_NOME = "NMMunicipio"
COL_MUNICIPIO_UF = "SGUF"

# ---- domínios ligados por ID -----------------------------------------------
COL_SITUACAO_ID = "IDSituacaoDocumentoLegal"
COL_SITUACAO_DESCRICAO = "DSSituacaoDocumentoLegal"
COL_TIPO_DOCUMENTO_LEGAL_ID = "IDTipoDocumentoLegal"
COL_TIPO_DOCUMENTO_LEGAL_DESCRICAO = "DSTipoDocumentoLegal"
COL_DOCUMENTO_LEGAL_ID = "IDDocumentoLegal"
COL_DOCUMENTO_LEGAL_DESCRICAO = "DSDocumentoLegal"
COL_FASE_ID = "IDFaseProcesso"
COL_FASE_DESCRICAO = "DSFaseProcesso"  # IDs 97, 98 e 99 têm descrição vazia
COL_TIPO_REQUERIMENTO_ID = "IDTipoRequerimento"
COL_TIPO_REQUERIMENTO_DESCRICAO = "DSTipoRequerimento"

# Colunas que a carga exige; se faltar alguma, a atualização falha com mensagem clara.
SCM_COLUNAS_OBRIGATORIAS: dict[str, tuple[str, ...]] = {
    SCM_ARQ_PROCESSO: (COL_DSPROCESSO, COL_PROCESSO_ATIVO, COL_PROCESSO_FASE_ID, COL_PROCESSO_AREA_HA),
    SCM_ARQ_TITULO: (
        COL_DSPROCESSO, COL_TITULO_NUMERO, COL_TITULO_DOCUMENTO_ID, COL_TITULO_TIPO_ID,
        COL_TITULO_SITUACAO, COL_TITULO_DATA_PUBLICACAO, COL_TITULO_VENCIMENTO,
    ),
    SCM_ARQ_EVENTO: (COL_DSPROCESSO, COL_EVENTO_ID, COL_EVENTO_DATA, COL_EVENTO_PUBLICACAO_DOU),
    SCM_ARQ_PESSOA: (COL_DSPROCESSO, COL_PP_PESSOA_ID, COL_PP_TIPO_RELACAO, COL_PP_INICIO_VIGENCIA,
                     COL_PP_FIM_VIGENCIA),
    SCM_ARQ_SUBSTANCIA: (COL_DSPROCESSO, COL_PS_SUBSTANCIA_ID, COL_PS_USO_ID, COL_PS_INICIO_VIGENCIA,
                         COL_PS_FIM_VIGENCIA),
    SCM_ARQ_MUNICIPIO: (COL_DSPROCESSO, COL_PM_MUNICIPIO_ID),
    SCM_ARQ_CAD_PESSOA: (COL_PESSOA_ID, COL_PESSOA_DOC, COL_PESSOA_TIPO, COL_PESSOA_NOME),
    SCM_ARQ_CAD_EVENTO: (COL_EVENTO_ID, COL_EVENTO_DESCRICAO),
    SCM_ARQ_CAD_SUBSTANCIA: (COL_SUBSTANCIA_ID, COL_SUBSTANCIA_NOME),
    SCM_ARQ_CAD_MUNICIPIO: (COL_MUNICIPIO_ID, COL_MUNICIPIO_NOME, COL_MUNICIPIO_UF),
    SCM_ARQ_SITUACAO: (COL_SITUACAO_ID, COL_SITUACAO_DESCRICAO),
    SCM_ARQ_TIPO_DOCUMENTO_LEGAL: (COL_TIPO_DOCUMENTO_LEGAL_ID, COL_TIPO_DOCUMENTO_LEGAL_DESCRICAO),
    SCM_ARQ_DOCUMENTO_LEGAL: (COL_DOCUMENTO_LEGAL_ID, COL_DOCUMENTO_LEGAL_DESCRICAO),
    SCM_ARQ_FASE: (COL_FASE_ID, COL_FASE_DESCRICAO),
    SCM_ARQ_TIPO_RELACAO: (COL_TIPO_RELACAO_ID, COL_TIPO_RELACAO_DESCRICAO),
    SCM_ARQ_TIPO_USO: (COL_USO_ID, COL_USO_DESCRICAO),
}

# =============================================================================
# Regras de domínio (CONFIRMADAS pelo usuário em 13/12/2026, Tarefa 1 passo 4)
# =============================================================================
# Situação do título (SituacaoDocumentoLegal.DSSituacaoDocumentoLegal).
# Cada linha de ProcessoTitulo é um ATO; a situação diz que ato é. Atos positivos
# trazem o vencimento vigente. Na dúvida, fora de vigor.
# Também confirmado (implementar na Tarefa 2): se o ato mais recente do processo
# (por DTPublicacao) está fora de vigor, o processo não tem título em vigor.
SITUACOES_EM_VIGOR: frozenset[str] = frozenset({
    "Outorgado",  # id 1
    "Renovado",  # id 2
    "Prorrogado",  # id 3
    "Retificado",  # id 4
    "Prorrogado - Covid 19",  # id 11
    "Concedido (anterior à carga)",  # id 99
})
SITUACOES_FORA_VIGOR: frozenset[str] = frozenset({
    "Nulo",  # id 5
    "Caduco/decaído/revogado",  # id 6
    "Cancelado",  # id 7
    "Cassado",  # id 8
    "Suspenso",  # id 9
    "Suspensão encerrada",  # id 10 - na dúvida (3 linhas, sem vencimento)
    "Reconstituído",  # id 12 - na dúvida (2 linhas)
})

# TipoRelacao.DSTipoRelacao (a barra invertida é literal no arquivo).
TIPO_RELACAO_TITULAR: frozenset[str] = frozenset({"Titular\\Requerente"})  # id 1
TIPO_RELACAO_ARRENDATARIO: frozenset[str] = frozenset({"Arrendatário"})  # id 2

# Publicação no D.O.U.: um evento de ProcessoEvento é publicação quando
#   DSPublicacaoDOU (COL_EVENTO_PUBLICACAO_DOU) não está vazio, OU
#   a descrição do evento (Evento.DSEvento) casa com DOU_REGRA.
# A data da publicação é DTEvento. "PUBLICAÇÃO:" / "PUBLICADO EM:" não casam.
DOU_REGRA = re.compile(r"\bPUBL\b")

# =============================================================================
# Número do processo
# =============================================================================
_RE_PROCESSO = re.compile(r"^(\d{3}\.\d{3}|\d{1,6})/(\d{4})$")


def normalizar_processo(s: str) -> str:
    """Formato canônico "831204/2019" (sem ponto e sem zeros à esquerda).

    Aceita o DSProcesso do SCM/SIGMINE ("001.341/1935") e o PROCESSO do SIGMINE
    ("1341/1935"). Levanta ValueError para qualquer outro formato.
    """
    m = _RE_PROCESSO.match(s.strip()) if isinstance(s, str) else None
    if not m:
        raise ValueError(f"número de processo em formato desconhecido: {s!r}")
    return f"{int(m.group(1).replace('.', ''))}/{m.group(2)}"
