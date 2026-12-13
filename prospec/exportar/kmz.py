"""Resultado da pesquisa em .kmz para o Google Earth (spec §2, item 5).

O KML é escrito direto no zip, um processo por vez, sem montar o documento em memória.
"""
from __future__ import annotations

import io
import zipfile
from html import escape as escape_html
from typing import Iterator
from xml.sax.saxutils import escape as escape_xml

import numpy as np
import shapely
from pyproj import Geod
from shapely.geometry.base import BaseGeometry

from prospec.busca.filtros import Obra
from prospec.busca.servico import Linha
from prospec.dominio.validade import Selo
from prospec.exportar import documento_titular, limpar, numero_br, texto_arrendatario, texto_dou

# Cores do esboço aprovado, em RGB. O KML usa aabbggrr (ver _cor).
_CORES_SELO = {
    Selo.VALIDO.value: ("valido", "1c7c3c"),                  # verde
    Selo.SEM_VENCIMENTO.value: ("sem-vencimento", "d99a00"),  # amarelo
    Selo.VENCIDO.value: ("vencido", "c0392b"),                # vermelho
    Selo.SEM_TITULO.value: ("sem-titulo", "8c8c8c"),          # cinza (também para selo desconhecido)
}
_COR_RAIO = "1f3b4d"
_ALFA_AREA = "4c"   # ~30%
_PONTOS_CIRCULO = 144


def _cor(rgb: str, alfa: str = "ff") -> str:
    return alfa + rgb[4:6] + rgb[2:4] + rgb[0:2]


def _estilos() -> str:
    partes = [f'<Style id="{ident}"><LineStyle><color>{_cor(rgb)}</color><width>2</width></LineStyle>'
              f'<PolyStyle><color>{_cor(rgb, _ALFA_AREA)}</color></PolyStyle></Style>'
              for ident, rgb in _CORES_SELO.values()]
    partes.append(f'<Style id="raio"><LineStyle><color>{_cor(_COR_RAIO)}</color><width>2</width></LineStyle></Style>')
    return "".join(partes)


def _nome(texto: str) -> str:
    return f"<name>{escape_xml(limpar(texto))}</name>"


def _coordenadas(pontos: np.ndarray) -> str:
    return "<coordinates>" + " ".join(f"{x:.7f},{y:.7f}" for x, y in pontos.tolist()) + "</coordinates>"


def _marcadores_da_obra(obra: Obra) -> Iterator[str]:
    yield f"<Placemark>{_nome('Obra')}<Point>{_coordenadas(np.array([[obra.lon, obra.lat]]))}</Point></Placemark>"
    if obra.raio_km <= 0:
        return
    azimutes = np.linspace(0.0, 360.0, _PONTOS_CIRCULO, endpoint=False)
    n = len(azimutes)
    lon, lat, _ = Geod(ellps="WGS84").fwd(np.full(n, obra.lon), np.full(n, obra.lat), azimutes,
                                          np.full(n, obra.raio_km * 1000.0))
    pontos = np.column_stack([lon, lat])
    pontos = np.vstack([pontos, pontos[:1]])
    raio = f"{obra.raio_km:g}".replace(".", ",")
    yield (f"<Placemark>{_nome(f'Raio de {raio} km')}<styleUrl>#raio</styleUrl>"
           f"<LineString><tessellate>1</tessellate>{_coordenadas(pontos)}</LineString></Placemark>")


def _poligonos(geom: BaseGeometry | None) -> list:
    """Os polígonos de qualquer geometria (multipolígono e coleção inclusive)."""
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "Polygon":
        return [geom]
    return [p for parte in getattr(geom, "geoms", ()) for p in _poligonos(parte)]


def _anel(tag: str, anel) -> str:
    return f"<{tag}><LinearRing>{_coordenadas(shapely.get_coordinates(anel))}</LinearRing></{tag}>"


def _poligono(p) -> str:
    buracos = "".join(_anel("innerBoundaryIs", a) for a in p.interiors)
    return f"<Polygon><tessellate>1</tessellate>{_anel('outerBoundaryIs', p.exterior)}{buracos}</Polygon>"


def _descricao(l: Linha, com_distancia: bool) -> str:
    campos = [
        ("Processo", l.processo),
        ("Fase atual", l.fase),
        ("Validade", l.selo),
        ("Vencimento", l.vencimento_texto),
        ("Publicação D.O.U.", texto_dou(l)),
        ("Substância", l.substancias),
        ("Tipo de uso", l.usos),
        ("Área (ha)", None if l.area_ha is None else numero_br(l.area_ha, 2)),
        ("Titular", l.titular),
        ("CPF/CNPJ", documento_titular(l)),
        ("Arrendatário (CPF/CNPJ)", texto_arrendatario(l)),
        ("Município", l.municipios),
        ("UF", l.uf),
    ]
    partes = [f"<b>{rotulo}:</b> {escape_html(limpar(valor))}" for rotulo, valor in campos if valor]
    if com_distancia and l.distancia_km is not None:
        partes.append(f"Distância da obra: {numero_br(l.distancia_km, 1)} km")  # texto corrido, sem marcação
    html = "<br/>".join(partes)
    # o escape do HTML troca todo ">", então o texto não consegue fechar o CDATA
    return f"<description><![CDATA[{html}]]></description>"


def _placemark(l: Linha, poligonos: list, com_distancia: bool) -> str:
    estilo = _CORES_SELO.get(l.selo, _CORES_SELO[Selo.SEM_TITULO.value])[0]
    area = "".join(_poligono(p) for p in poligonos)
    if len(poligonos) > 1:
        area = f"<MultiGeometry>{area}</MultiGeometry>"
    return (f"<Placemark>{_nome(l.processo)}{_descricao(l, com_distancia)}"
            f"<styleUrl>#{estilo}</styleUrl>{area}</Placemark>")


def gerar_kmz(linhas: list[Linha], geoms: dict[str, BaseGeometry], obra: Obra | None) -> bytes:
    """Um polígono por processo, com cor pelo selo; com obra, também o marcador, o círculo do raio
    e a `distancia_km` de cada linha na descrição. Linhas sem geometria de área ficam de fora."""
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as z:
        with io.TextIOWrapper(z.open("doc.kml", "w"), encoding="utf-8") as kml:
            kml.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                      '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>')
            kml.write(_nome("Prospecção ANM") + _estilos())
            if obra is not None:
                kml.writelines(_marcadores_da_obra(obra))
            for linha in linhas:
                poligonos = _poligonos(geoms.get(linha.processo))
                if poligonos:
                    kml.write(_placemark(linha, poligonos, obra is not None))
            kml.write("</Document></kml>\n")
    return saida.getvalue()
