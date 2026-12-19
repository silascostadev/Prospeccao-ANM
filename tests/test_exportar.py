import colorsys
import io
import zipfile
from datetime import date
from xml.etree import ElementTree as ET

import duckdb
import pytest
import shapely
from conftest import HOJE_EXEMPLO
from openpyxl import load_workbook
from shapely.geometry import GeometryCollection, LineString, MultiPolygon, Point, Polygon

from prospec.busca.filtros import Filtros, Obra
from prospec.busca.geo import distancia_km
from prospec.busca.servico import Linha, geometrias, pesquisar
from prospec.exportar.excel import COLUNAS_EXCEL, gerar_excel
from prospec.ordem_colunas import CHAVES_PADRAO
from prospec.exportar.kmz import gerar_kmz

K = "{http://www.opengis.net/kml/2.2}"
OBRA = Obra(lat=-20.0, lon=-44.0, raio_km=60)


def _linha(processo="999001/2010", **campos) -> Linha:
    base = dict(processo=processo, fase="Licenciamento", selo="Válido", vencimento=date(2029, 10, 14),
                vencimento_texto="14/10/2029", dou_data=date(2016, 3, 8), substancias="AREIA",
                usos="Construção civil", area_ha=48.9, titular="MINERADORA EXEMPLO LTDA",
                titular_doc="12345678000199", arrendatario=None, arrendatario_doc=None,
                municipios="BELO HORIZONTE", uf="MG")
    base.update(campos)
    return Linha(**base)


def _quadrado(x=-44.1, y=-20.1, lado=0.01) -> Polygon:
    return Polygon([(x, y), (x + lado, y), (x + lado, y + lado), (x, y + lado)])


def _planilha(dados: bytes):
    return load_workbook(io.BytesIO(dados)).active


def _como_dict(ws, linha=2) -> dict:
    return {c.value: ws.cell(linha, c.column) for c in ws[1]}


def _kml(dados: bytes):
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        assert z.namelist() == ["doc.kml"]
        return ET.fromstring(z.read("doc.kml"))


def _placemarks(raiz) -> dict:
    return {p.findtext(f"{K}name"): p for p in raiz.iter(f"{K}Placemark")}


def _descricao(placemark) -> str:
    return placemark.findtext(f"{K}description")


def _coordenadas(elemento) -> list[tuple[float, float]]:
    texto = elemento.findtext(f".//{K}coordinates")
    return [tuple(float(v) for v in ponto.split(",")[:2]) for ponto in texto.split()]


# ---------------------------------------------------------------- Excel

def test_colunas_na_ordem_do_spec():
    assert COLUNAS_EXCEL == [
        "Processo", "Fase atual", "Validade", "Vencimento", "Publicação D.O.U.", "Substância", "Tipo de uso",
        "Área (ha)", "Titular", "CPF/CNPJ", "Arrendatário (CPF/CNPJ)", "Município", "UF", "Distância da obra (km)"]


def test_excel_cabecalho_e_linhas():
    ws = _planilha(gerar_excel([_linha(), _linha("999002/2019", selo="Vencido")], com_distancia=False))
    assert [c.value for c in ws[1]] == COLUNAS_EXCEL[:-1]
    assert all(c.font.bold for c in ws[1])
    assert ws.max_row == 3
    c = _como_dict(ws)
    assert c["Processo"].value == "999001/2010"
    assert c["Validade"].value == "Válido" and c["Validade"].data_type == "s"
    assert c["Área (ha)"].data_type == "n" and c["Área (ha)"].value == pytest.approx(48.9)
    assert c["Área (ha)"].number_format == "#,##0.00"
    assert c["Vencimento"].value.date() == date(2029, 10, 14)
    assert c["Vencimento"].number_format == "dd/mm/yyyy"
    assert c["Publicação D.O.U."].value == "Sim · 08/03/2016"
    assert c["CPF/CNPJ"].value == "12345678000199" and c["CPF/CNPJ"].data_type == "s"
    assert c["Arrendatário (CPF/CNPJ)"].value is None
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref == "A1:M3"


def test_excel_com_distancia():
    ws = _planilha(gerar_excel([_linha(distancia_km=12.44)], com_distancia=True))
    assert [c.value for c in ws[1]] == COLUNAS_EXCEL
    c = _como_dict(ws)["Distância da obra (km)"]
    assert c.value == pytest.approx(12.44) and c.number_format == "#,##0.0"
    assert ws.auto_filter.ref == "A1:N2"


def _na_frente(*chaves):
    """Ordem completa (como a tela manda) com `chaves` no começo."""
    return [*chaves, *(c for c in CHAVES_PADRAO if c not in chaves)]


def test_excel_na_ordem_pedida():
    ws = _planilha(gerar_excel([_linha(uf="MG", area_ha=48.9)], com_distancia=False,
                               colunas=_na_frente("uf", "distancia_km", "area_ha", "processo")))
    cab = [c.value for c in ws[1]]
    assert cab[:3] == ["UF", "Área (ha)", "Processo"]
    assert "Distância da obra (km)" not in cab and len(cab) == 13
    linha = list(ws.iter_rows(min_row=2, values_only=True))[0]
    assert linha[0] == "MG" and linha[1] == 48.9


def test_excel_formato_segue_a_coluna():
    wb = load_workbook(io.BytesIO(gerar_excel([_linha(area_ha=48.9)], com_distancia=False,
                                              colunas=_na_frente("area_ha"))))
    assert wb.active["A2"].number_format == "#,##0.00"
    assert wb.active.column_dimensions["A"].width == 12


def test_excel_sem_linhas():
    ws = _planilha(gerar_excel([], com_distancia=False))
    assert [c.value for c in ws[1]] == COLUNAS_EXCEL[:-1]
    assert ws.max_row == 1 and ws.auto_filter.ref == "A1:M1"


def test_excel_campos_ausentes_e_datas_sem_vencimento():
    linhas = [
        _linha(vencimento=None, vencimento_texto="Indeterminado", dou_data=None, area_ha=None,
               titular="SEM DOC", titular_doc=None),
        _linha(vencimento=None, vencimento_texto="—", titular=None, titular_doc=None),
        _linha(vencimento=date(202, 1, 1), vencimento_texto="01/01/0202"),  # Excel não tem datas < 1900
    ]
    ws = _planilha(gerar_excel(linhas, com_distancia=False))
    a, b, c = (_como_dict(ws, n) for n in (2, 3, 4))
    assert a["Vencimento"].value == "Indeterminado"
    assert a["Publicação D.O.U."].value == "Não"
    assert a["Área (ha)"].value is None
    assert a["CPF/CNPJ"].value == "não informado"
    assert b["Vencimento"].value == "—"
    assert b["Titular"].value is None and b["CPF/CNPJ"].value is None
    assert c["Vencimento"].value == "01/01/0202"


@pytest.mark.parametrize("nomes,docs,esperado", [
    ("FULANO", "***456789**", "FULANO (***456789**)"),
    ("A LTDA; B LTDA", "111; não informado", "A LTDA (111); B LTDA (não informado)"),
    ("A; FILHOS LTDA", "111", "A; FILHOS LTDA (111)"),  # nome com "; ": não dá para parear
    ("FULANO", None, "FULANO (não informado)"),
])
def test_excel_arrendatario_numa_coluna(nomes, docs, esperado):
    ws = _planilha(gerar_excel([_linha(arrendatario=nomes, arrendatario_doc=docs)], com_distancia=False))
    assert _como_dict(ws)["Arrendatário (CPF/CNPJ)"].value == esperado


@pytest.mark.parametrize("texto", ['=HYPERLINK("http://x","y")', "+1+1", "-2+3", "@SUM(A1)", "#N/A"])
def test_excel_texto_da_anm_nunca_vira_formula(texto):
    ws = _planilha(gerar_excel([_linha(titular=texto, fase=texto)], com_distancia=False))
    for coluna in ("Titular", "Fase atual"):
        c = _como_dict(ws)[coluna]
        assert c.value == texto and c.data_type == "s"
    with zipfile.ZipFile(io.BytesIO(gerar_excel([_linha(titular=texto)], com_distancia=False))) as z:
        assert b"<f>" not in z.read("xl/worksheets/sheet1.xml")


def test_excel_remove_caracteres_ilegais_no_xml():
    ws = _planilha(gerar_excel([_linha(titular="ZÉ\x00 DA\x0b SILVA\x1f￾\ud800")], com_distancia=False))
    assert _como_dict(ws)["Titular"].value == "ZÉ DA SILVA"


# ---------------------------------------------------------------- KMZ

def test_kmz_tem_poligonos_e_obra():
    linhas = [_linha(distancia_km=12.4), _linha("999002/2019", distancia_km=1234.56)]
    geoms = {l.processo: _quadrado() for l in linhas}
    raiz = _kml(gerar_kmz(linhas, geoms, OBRA))
    marcas = _placemarks(raiz)
    assert len([p for p in marcas.values() if p.find(f".//{K}Polygon") is not None]) == 2
    assert set(marcas) == {"999001/2010", "999002/2019", "Obra", "Raio de 60 km"}
    assert _coordenadas(marcas["Obra"]) == [(-44.0, -20.0)]
    circulo = _coordenadas(marcas["Raio de 60 km"])
    assert len(circulo) >= 73 and circulo[0] == circulo[-1]
    for lon, lat in circulo:
        assert distancia_km(OBRA.lat, OBRA.lon, Point(lon, lat)) == pytest.approx(60, abs=0.01)
    assert "Distância da obra: 12,4 km" in _descricao(marcas["999001/2010"])
    assert "Distância da obra: 1.234,6 km" in _descricao(marcas["999002/2019"])


def test_kmz_sem_obra():
    raiz = _kml(gerar_kmz([_linha()], {"999001/2010": _quadrado()}, None))
    assert set(_placemarks(raiz)) == {"999001/2010"}
    assert "Distância" not in _descricao(_placemarks(raiz)["999001/2010"])


def test_kmz_raio_zero_so_marca_a_obra():
    raiz = _kml(gerar_kmz([], {}, Obra(lat=-20.0, lon=-44.0, raio_km=0)))
    assert set(_placemarks(raiz)) == {"Obra"}


def test_kmz_descricao_tem_os_dados_do_processo():
    linha = _linha(arrendatario="FULANO", arrendatario_doc="***456789**", area_ha=1000.0)
    texto = _descricao(_placemarks(_kml(gerar_kmz([linha], {linha.processo: _quadrado()}, None)))[linha.processo])
    for trecho in ("999001/2010", "Licenciamento", "Válido", "14/10/2029", "Sim · 08/03/2016", "AREIA",
                   "Construção civil", "1.000,00", "MINERADORA EXEMPLO LTDA", "12345678000199",
                   "Arrendatário (CPF/CNPJ)", "FULANO (***456789**)", "BELO HORIZONTE", "MG"):
        assert trecho in texto
    sem = _linha()
    texto = _descricao(_placemarks(_kml(gerar_kmz([sem], {sem.processo: _quadrado()}, None)))[sem.processo])
    assert "Arrendatário" not in texto


def test_kmz_cor_por_selo():
    selos = {"Válido": "1/1", "Sem vencimento": "2/1", "Vencido": "3/1", "Sem título": "4/1"}
    linhas = [_linha(p, selo=s) for s, p in selos.items()]
    raiz = _kml(gerar_kmz(linhas, {l.processo: _quadrado() for l in linhas}, None))
    estilos = {e.get("id"): e for e in raiz.iter(f"{K}Style")}

    def hsv(cor_kml: str):
        aabbggrr = bytes.fromhex(cor_kml)
        b, g, r = aabbggrr[1:]
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        return h * 360, s

    cores = {}
    for selo, processo in selos.items():
        url = _placemarks(raiz)[processo].findtext(f"{K}styleUrl")
        estilo = estilos[url.removeprefix("#")]
        linha_cor = estilo.findtext(f"{K}LineStyle/{K}color")
        area_cor = estilo.findtext(f"{K}PolyStyle/{K}color")
        assert linha_cor[:2] == "ff" and 0 < int(area_cor[:2], 16) < 255  # borda opaca, área translúcida
        assert area_cor[2:] == linha_cor[2:]
        cores[selo] = hsv(linha_cor)

    assert 90 <= cores["Válido"][0] <= 160 and cores["Válido"][1] > 0.5              # verde
    assert 35 <= cores["Sem vencimento"][0] <= 65 and cores["Sem vencimento"][1] > 0.5  # amarelo
    assert (cores["Vencido"][0] <= 15 or cores["Vencido"][0] >= 345) and cores["Vencido"][1] > 0.5  # vermelho
    assert cores["Sem título"][1] < 0.2                                              # cinza


def test_kmz_preserva_multipoligonos_e_buracos():
    furado = Polygon(_quadrado(lado=0.05).exterior.coords, [_quadrado(-44.09, -20.09).exterior.coords,
                                                            _quadrado(-44.07, -20.07).exterior.coords])
    multi = MultiPolygon([furado, _quadrado(-43.0, -19.0)])
    colecao = GeometryCollection([MultiPolygon([_quadrado(), _quadrado(-43.0, -19.0)]),
                                  LineString([(0, 0), (1, 1)]), _quadrado(-42.0, -18.0)])
    geoms = {"1/1": multi, "2/1": colecao, "3/1": furado}
    marcas = _placemarks(_kml(gerar_kmz([_linha(p) for p in geoms], geoms, None)))

    poligonos = marcas["1/1"].findall(f"{K}MultiGeometry/{K}Polygon")
    assert [len(p.findall(f"{K}innerBoundaryIs")) for p in poligonos] == [2, 0]
    assert len(marcas["2/1"].findall(f"{K}MultiGeometry/{K}Polygon")) == 3
    unico = marcas["3/1"].find(f"{K}Polygon")
    lido = Polygon(_coordenadas(unico.find(f"{K}outerBoundaryIs")),
                   [_coordenadas(i) for i in unico.findall(f"{K}innerBoundaryIs")])
    assert shapely.equals_exact(lido, furado, 1e-7)


def test_kmz_ignora_linha_sem_geometria():
    linhas = [_linha(p) for p in ("1/1", "2/1", "3/1", "4/1", "5/1")]
    geoms = {"1/1": _quadrado(), "3/1": Polygon(), "4/1": LineString([(0, 0), (1, 1)]), "5/1": None}
    assert set(_placemarks(_kml(gerar_kmz(linhas, geoms, None)))) == {"1/1"}


def test_kmz_escapa_texto_da_anm():
    mal = 'A & B <script>x</script> ]]> <![CDATA[ "q"\x00\x0b￾'
    linha = _linha(titular=mal, fase=mal, arrendatario=mal, arrendatario_doc="1")
    linha.processo = "1/1<&"
    marcas = _placemarks(_kml(gerar_kmz([linha], {linha.processo: _quadrado()}, None)))  # XML bem formado
    assert set(marcas) == {"1/1<&"}
    texto = _descricao(marcas["1/1<&"])
    assert "<script>" not in texto
    assert "A &amp; B &lt;script&gt;x&lt;/script&gt; ]]&gt; &lt;![CDATA[ &quot;q&quot;" in texto


def test_exportar_resultado_da_busca(base_exemplo):
    obra = Obra(lat=-19.995, lon=-43.995, raio_km=150)
    with duckdb.connect(str(base_exemplo), read_only=True) as con:
        linhas = pesquisar(con, Filtros(selos=[]), obra, {}, HOJE_EXEMPLO)
        geoms = geometrias(con, [l.processo for l in linhas])
    assert len(linhas) == 5
    ws = _planilha(gerar_excel(linhas, com_distancia=True))
    assert ws.max_row == 6
    marcas = _placemarks(_kml(gerar_kmz(linhas, geoms, obra)))
    assert {l.processo for l in linhas} <= set(marcas)
    assert "Distância da obra: 0,0 km" in _descricao(marcas["999001/2010"])
