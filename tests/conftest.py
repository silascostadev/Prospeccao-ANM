"""Fixtures compartilhadas.

`zips_exemplo` é uma fábrica: `zips_exemplo()` devolve `(BRASIL.zip, microdados-scm.zip)` mínimos,
com o mesmo layout dos arquivos reais (docs/superpowers/specs/anm-dados-reais.md). Pessoas,
números de processo e textos livres são inventados; os IDs de domínio são os reais.

Parâmetros da fábrica (para simular quebra de formato):
- `sem_coluna=("ProcessoTitulo.txt", "DTVencimento")` ou `("BRASIL.shp", "AREA_HA")`: omite a coluna;
- `sem_arquivo="Evento.txt"` ou `"BRASIL.dbf"`: omite o arquivo do zip;
- `alterar_scm={"ProcessoTitulo.txt": funcao}`: `funcao(texto) -> texto` antes de gravar.

Os valores esperados abaixo valem para hoje = HOJE_EXEMPLO (13/12/2026):

| processo    | fase SCM            | selo           | vencimento | D.O.U.     | observação |
|-------------|---------------------|----------------|------------|------------|------------|
| 999001/2010 | Licenciamento       | Válido         | 14/10/2029 | 08/03/2016 | 2 polígonos; arrendatário com CPF mascarado; evento D.O.U. futuro (2027) ignorado; GRANITO só a partir de 2027 (não entra) |
| 999002/2019 | Autorização de Pesquisa | Vencido    | 01/10/2023 | 23/09/2019 | GNAISSE (Brita); titular e arrendatário que só começam em 2027 (não entram) |
| 999003/2015 | Concessão de Lavra  | Sem vencimento | —          | —          | titular sem CPF/CNPJ; geometria inválida (laço); 2 municípios; substância encerrada; 3 arrendatários com º, ª e ´ no nome |
| 999004/2020 | (SIGMINE) REQUERIMENTO DE PESQUISA | Sem título | — | —   | sem dados no SCM; titular = NOME do SIGMINE |
| 999005/2018 | Licenciamento       | Válido         | 01/02/2027 | 10/03/2025 | 2 titulares; arrendatário com CNPJ; UF só no SCM; situação desconhecida num ato antigo |

O SCM ainda traz 999.009/2000, que não está no SIGMINE e não pode entrar na base.
"""
from __future__ import annotations

import itertools
import zipfile
from datetime import date
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import Polygon

HOJE_EXEMPLO = date(2026, 12, 13)


def _quadrado(x: float, y: float, lado: float = 0.01) -> Polygon:
    return Polygon([(x, y, 0), (x + lado, y, 0), (x + lado, y + lado, 0), (x, y + lado, 0), (x, y, 0)])


# laço (bowtie): polígono inválido, como as 499 geometrias inválidas do SIGMINE
_LACO = Polygon([(-43.80, -20.00, 0), (-43.79, -19.99, 0), (-43.79, -20.00, 0), (-43.80, -19.99, 0), (-43.80, -20.00, 0)])

_SIGMINE = [
    # PROCESSO, NUMERO, ANO, AREA_HA, ID, FASE, ULT_EVENTO, NOME, SUBS, USO, UF, DSProcesso, geometria
    ("999001/2010", 999001, 2010, 110.5, "{00000000-0000-0000-0000-000000000001}", "LICENCIAMENTO",
     "1740 - PLG/RAL RETIFICADOR EXIGÊNCIA DE APRESENTAÇÃO PUBL EM 08/03/2016", "MINERADORA EXEMPLO LTDA",
     "AREIA", "Construção civil", "MG", "999.001/2010", _quadrado(-44.00, -20.00)),
    ("999001/2010", 999001, 2010, 100.25, "{00000000-0000-0000-0000-000000000002}", "LICENCIAMENTO",
     "1740 - PLG/RAL RETIFICADOR EXIGÊNCIA DE APRESENTAÇÃO PUBL EM 08/03/2016", "MINERADORA EXEMPLO LTDA",
     "AREIA", "Construção civil", "MG", "999.001/2010", _quadrado(-43.98, -20.00)),
    ("999002/2019", 999002, 2019, 1000.0, "{00000000-0000-0000-0000-000000000003}", "AUTORIZAÇÃO DE PESQUISA",
     "323 - AUT PESQ/ALVARÁ DE PESQUISA 03 ANOS PUBL EM 23/09/2019", "FULANO DE TAL",
     "GNAISSE", "Brita", "MG", "999.002/2019", _quadrado(-43.90, -19.90)),
    ("999003/2015", 999003, 2015, 48.9, "{00000000-0000-0000-0000-000000000004}", "CONCESSÃO DE LAVRA",
     "136 - REQ PESQ/DOCUMENTO DIVERSO PROTOC EM 01/02/2020", "PEDREIRA SEM DOCUMENTO LTDA",
     "AREIA", "Construção civil", "MG", "999.003/2015", _LACO),
    ("999004/2020", 999004, 2020, 25.0, "{00000000-0000-0000-0000-000000000005}", "REQUERIMENTO DE PESQUISA",
     "100 - REQ PESQ/REQUERIMENTO PESQUISA PROTOC EM 02/03/2020", "SICRANO MINERACAO",
     "AREIA", "Construção civil", "MG", "999.004/2020", _quadrado(-43.70, -19.80)),
    ("999005/2018", 999005, 2018, 12.34, "{00000000-0000-0000-0000-000000000006}", "LICENCIAMENTO",
     "1199 - LICEN/INTERDIÇÃO DA LAVRA APLICADA EM 10/03/2025", "AREAL DOIS IRMAOS LTDA",
     "AREIA", "Construção civil", "DADO NÃO CADASTRADO", "999.005/2018", _quadrado(-44.20, -19.95)),
]
_SIG_CAMPOS = ("PROCESSO", "NUMERO", "ANO", "AREA_HA", "ID", "FASE", "ULT_EVENTO", "NOME", "SUBS", "USO", "UF",
               "DSProcesso")

# Texto de cada .txt do SCM. "<81>" vira o byte 0x81 (indefinido no cp1252, existe em Pessoa.txt real).
_SCM: dict[str, str] = {
    "Processo.txt": """\
DSProcesso;NRProcesso;NRAnoProcesso;BTAtivo;NRNUP;IDTipoRequerimento;IDFaseProcesso;IDUnidadeAdministrativaRegional;IDUnidadeProtocolizadora;DTProtocolo;DTPrioridade;QTAreaHA
999.001/2010;999001;2010;S;27203.999001/2010-00;5;7;3;27203;2010-05-10 00:00:00;2010-05-10 00:00:00;210,75
999.002/2019;999002;2019;S;27203.999002/2019-00;1;2;3;27203;2019-02-01 00:00:00;2019-02-01 00:00:00;1000,00
999.003/2015;999003;2015;S;27203.999003/2015-00;1;4;3;27203;2015-01-20 00:00:00;2015-01-20 00:00:00;48,90
999.005/2018;999005;2018;S;27203.999005/2018-00;5;7;3;27203;2018-07-01 00:00:00;2018-07-01 00:00:00;12,34
999.009/2000;999009;2000;N;27203.999009/2000-00;1;2;3;27203;2000-01-01 00:00:00;2000-01-01 00:00:00;500,00
""",
    "ProcessoTitulo.txt": """\
DSProcesso;NRTitulo;IDDocumentoLegal;IDTipoDocumentoLegal;IDSituacaoDocumentoLegal;DTPublicacao;DTVencimento
999.001/2010;99001;914;3;3;2023-05-05;2029-10-14
999.001/2010;99001;701;3;1;2011-12-13;2012-01-29
999.001/2010;99001;701;3;3;2012-04-26;2020-02-10
999.002/2019;99002;322;1;1;2020-09-23;2022-09-23
999.002/2019;99002;2481;1;11;2021-10-01;2023-10-01
999.003/2015;99003;401;4;1;2018-06-01;
999.005/2018;99005;914;3;1;2024-01-10;2027-02-01
999.005/2018;99005;701;3;50;2019-01-01;2020-01-01
999.009/2000;99009;322;1;1;2000-06-01;2030-06-01
""",
    "ProcessoEvento.txt": """\
DSProcesso;IDEvento;DTEvento;OBEvento;DSPublicacaoDOU
999.001/2010;700;2010-05-10;;
999.001/2010;1740;2016-03-08;Relação Relação SEÇÃO 1 - DESPACHOS - 38/2016 - Superintendência / MG - Despachos do Superintendente;Determina cumprimento de exigência- RAL RETIFICADOR/Prazo 30 dias 999.001/2010-MINERADORA EXEMPLO LTDA-OF. N°1/2016-Sup
999.001/2010;323;2027-01-15;data futura (erro da fonte);
999.002/2019;700;2019-02-01;;
999.002/2019;136;2019-03-08;Juntada 99999-000001/2019 – SOLICITA AGILIZAÇÃO;
999.002/2019;323;2019-09-23;;
999.003/2015;136;2020-02-01;;
999.005/2018;1199;2025-03-10;Relação SEÇÃO 1 - DESPACHOS;Interdição da lavra aplicada 999.005/2018
999.009/2000;323;2000-06-01;;
""",
    "ProcessoPessoa.txt": """\
DSProcesso;IDPessoa;IDTipoRelacao;IDTipoResponsabilidadeTecnica;IDTipoRepresentacaoLegal;DTPrazoArrendamento;DTInicioVigencia;DTFimVigencia
999.001/2010;99000001;1;0;;;2010-05-10;
999.001/2010;99000002;2;0;;2030-12-31;2021-01-15;
999.001/2010;99000003;9;0;;;2010-05-10;
999.001/2010;99000006;1;0;;;2005-01-01;2010-05-09
999.002/2019;99000002;1;0;;;2019-02-01;
999.002/2019;99000008;2;0;;2030-12-31;2027-01-01;
999.002/2019;99000005;1;0;;;2027-01-01;
999.003/2015;99000004;1;0;;;2015-01-20;
999.003/2015;99000010;2;0;;2030-12-31;2016-01-01;
999.003/2015;99000011;2;0;;2030-12-31;2016-01-01;
999.003/2015;99000012;2;0;;2030-12-31;2016-01-01;
999.005/2018;99000007;1;0;;;2018-07-01;
999.005/2018;99000005;1;0;;;2018-07-01;
999.005/2018;99000008;2;0;;2027-06-30;2022-01-01;2027-06-30
999.005/2018;99000006;2;0;;2021-12-31;2019-01-01;2021-12-31
999.009/2000;99000006;1;0;;;2000-01-01;
""",
    "Pessoa.txt": """\
IDPessoa;NRCPFCNPJ;TPPessoa;NMPessoa
99000001;12345678000199;J;MINERADORA EXEMPLO LTDA
99000002;***456789**;F;FULANO DE TAL
99000003;***987654**;F;BELTRANO GEOLOGO
99000004;;J;PEDREIRA SEM DOCUMENTO LTDA
99000005;98765432000155;J;AREAL DOIS IRMAOS LTDA
99000006;***000111**;F;ANTIGO TITULAR
99000007;***111222**;F;ZÉ DA SILVA<81>
99000008;11222333000144;J;BRITAS ARRENDA LTDA
99000010;00394452000103;J;11º BATALHÃO DE ENGENHARIA E CONSTRUÇÃO
99000011;55666777000188;J;CONSTRUTORA TOMAZ LTDª
99000012;44555666000177;J;MINERAÇÃO SERRA D´AGUA LTDA
""",
    "ProcessoSubstancia.txt": """\
DSProcesso;IDSubstancia;IDTipoUsoSubstancia;IDMotivoEncerramentoSubstancia;DTInicioVigencia;DTFimVigencia
999.001/2010;200200;1;;2010-05-10;
999.001/2010;706100;9;;2027-03-01;
999.002/2019;705700;9;;2019-02-01;
999.003/2015;706100;9;;2015-01-20;
999.003/2015;200200;1;;2015-01-20;
999.003/2015;200900;1;1;2015-01-20;2020-01-01
999.005/2018;200200;1;;2018-07-01;
999.009/2000;706100;9;;2000-01-01;
""",
    "ProcessoMunicipio.txt": """\
DSProcesso;IDMunicipio
999.001/2010;3106200
999.002/2019;3118601
999.003/2015;3118601
999.003/2015;3106200
999.005/2018;3106705
999.009/2000;3106200
""",
    "Evento.txt": """\
IDEvento;DSEvento
100;REQ PESQ/REQUERIMENTO PESQUISA PROTOC
136;REQ PESQ/DOCUMENTO DIVERSO PROTOC
323;AUT PESQ/ALVARÁ DE PESQUISA 03 ANOS PUBL
700;REQ LICEN/REQUERIMENTO LICENCIAMENTO PROTOC
1199;LICEN/INTERDIÇÃO DA LAVRA APLICADA
1740;PLG/RAL RETIFICADOR EXIGÊNCIA DE APRESENTAÇÃO PUBL
""",
    "Substancia.txt": """\
IDSubstancia;NMSubstancia
200200;AREIA
200900;SAIBRO
705700;GNAISSE
706100;GRANITO
""",
    "Municipio.txt": """\
IDMunicipio;NMMunicipio;SGUF
3106200;BELO HORIZONTE;MG
3106705;BETIM;MG
3118601;CONTAGEM;MG
4300001;Área Operacional "Lagoa Mirim";RS
""",
    "SituacaoDocumentoLegal.txt": """\
IDSituacaoDocumentoLegal;DSSituacaoDocumentoLegal
1;Outorgado
2;Renovado
3;Prorrogado
4;Retificado
5;Nulo
6;Caduco/decaído/revogado
7;Cancelado
8;Cassado
9;Suspenso
10;Suspensão encerrada
11;Prorrogado - Covid 19
12;Reconstituído
50;Situação Nova de Teste
99;Concedido (anterior à carga)
""",
    "TipoDocumentoLegal.txt": """\
IDTipoDocumentoLegal;DSTipoDocumentoLegal
1;Alvará de Pesquisa
3;Registro de Licença
4;Portaria de Lavra
99;***
""",
    "DocumentoLegal.txt": """\
IDDocumentoLegal;DSDocumentoLegal
322;APU2 AUT PESQ/ALVARÁ DE PESQUISA 02 ANOS PUBL
401;CLAV CONCESSÃO DE LAVRA
701;LCMN LICENCIAMENTO
914;LCMN LICENCIAMENTO
2481;VENCIMENTO ALVARÁ ALTERADO RESOLUÇÃO 76/2021 - COVID
""",
    "FaseProcesso.txt": """\
IDFaseProcesso;DSFaseProcesso
0;Reconhecimento Geológico
1;Requerimento de Pesquisa
2;Autorização de Pesquisa
3;Requerimento de Lavra
4;Concessão de Lavra
7;Licenciamento
8;Disponibilidade
99;
""",
    "TipoRelacao.txt": """\
IDTipoRelacao;DSTipoRelacao
1;Titular\\Requerente
2;Arrendatário
3;Responsável Técnico Memorial Descritivo
4;Representante Legal
9;Responsável Técnico
""",
    "TipoUsoSubstancia.txt": """\
IDTipoUsoSubstancia;DSTipoUsoSubstancia
1;Construção civil
9;Brita
21;Industrial
99;Demais substâncias
""",
    "TipoRequerimento.txt": """\
IDTipoRequerimento;DSTipoRequerimento
1;Requerimento de Pesquisa
5;Requerimento de Licenciamento
""",
}


def _sem_coluna(texto: str, coluna: str) -> str:
    linhas = texto.splitlines()
    cab = linhas[0].split(";")
    i = cab.index(coluna)
    return "\n".join(";".join(c for j, c in enumerate(l.split(";")) if j != i) for l in linhas) + "\n"


def _gravar_sigmine(pasta: Path, sem_coluna: str | None, sem_arquivo: str | None) -> Path:
    shp_dir = pasta / "shp"
    shp_dir.mkdir()
    campos = [c for c in _SIG_CAMPOS if c != sem_coluna]
    dados = {c: [linha[_SIG_CAMPOS.index(c)] for linha in _SIGMINE] for c in campos}
    gdf = gpd.GeoDataFrame(dados, geometry=[linha[-1] for linha in _SIGMINE], crs="EPSG:4674")
    gdf.to_file(shp_dir / "BRASIL.shp", driver="ESRI Shapefile", encoding="UTF-8")
    zip_path = pasta / "BRASIL.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for arq in sorted(shp_dir.iterdir()):
            if arq.name != sem_arquivo:
                z.write(arq, arq.name)
    return zip_path


def _gravar_scm(pasta: Path, sem_coluna: tuple[str, str] | None, sem_arquivo: str | None, alterar_scm) -> Path:
    zip_path = pasta / "microdados-scm.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, texto in _SCM.items():
            if nome == sem_arquivo:
                continue
            if sem_coluna and sem_coluna[0] == nome:
                texto = _sem_coluna(texto, sem_coluna[1])
            if alterar_scm and nome in alterar_scm:
                texto = alterar_scm[nome](texto)
            dados = texto.replace("\n", "\r\n").encode("cp1252").replace(b"<81>", b"\x81")
            z.writestr(nome, dados)
    return zip_path


def _fabricar_zips(pasta: Path, sem_coluna: tuple[str, str] | None = None, sem_arquivo: str | None = None,
                   alterar_scm: dict | None = None) -> tuple[Path, Path]:
    pasta.mkdir()
    sig_coluna = sem_coluna[1] if sem_coluna and sem_coluna[0].startswith("BRASIL.") else None
    scm_coluna = sem_coluna if sem_coluna and not sem_coluna[0].startswith("BRASIL.") else None
    sig_arquivo = sem_arquivo if sem_arquivo and sem_arquivo.startswith("BRASIL.") else None
    scm_arquivo = sem_arquivo if sem_arquivo and not sem_arquivo.startswith("BRASIL.") else None
    return (_gravar_sigmine(pasta, sig_coluna, sig_arquivo),
            _gravar_scm(pasta, scm_coluna, scm_arquivo, alterar_scm))


@pytest.fixture
def zips_exemplo(tmp_path):
    contador = itertools.count()

    def fabricar(sem_coluna: tuple[str, str] | None = None, sem_arquivo: str | None = None,
                 alterar_scm: dict | None = None) -> tuple[Path, Path]:
        return _fabricar_zips(tmp_path / f"zips_{next(contador)}", sem_coluna, sem_arquivo, alterar_scm)

    return fabricar


@pytest.fixture(scope="session")
def base_exemplo(tmp_path_factory) -> Path:
    """Caminho de um anm.duckdb montado uma vez (por sessão) a partir dos zips de exemplo, com
    hoje = HOJE_EXEMPLO. Só leitura: abra com `duckdb.connect(str(caminho), read_only=True)`."""
    from prospec.anm.carga import construir_base

    pasta = tmp_path_factory.mktemp("base_exemplo")
    sig, scm = _fabricar_zips(pasta / "zips")
    destino = pasta / "anm.duckdb"
    construir_base(sig, scm, destino, HOJE_EXEMPLO)
    return destino
