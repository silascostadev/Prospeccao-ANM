import math

import pytest
from pyproj import Geod
from shapely.geometry import MultiPolygon, Point, Polygon, box

from prospec.busca.geo import bbox_graus, distancia_km, distancias_km, toca_raio


def test_ponto_dentro_distancia_zero():
    area = box(-44.0, -20.0, -43.9, -19.9)
    assert distancia_km(-19.95, -43.95, area) == 0.0
    # na borda também é 0
    assert distancia_km(-19.95, -44.0, area) == pytest.approx(0.0, abs=1e-9)


def test_distancia_conhecida():
    # obra no equador, borda esquerda do quadrado a 0,1° de longitude a leste
    quadrado = box(0.1, -0.05, 0.2, 0.05)
    assert distancia_km(0.0, 0.0, quadrado) == pytest.approx(11.13, abs=0.05)


def test_distancia_multipoligono_usa_parte_mais_proxima():
    mp = MultiPolygon([box(1.0, -0.05, 1.1, 0.05), box(0.1, -0.05, 0.2, 0.05)])
    assert distancia_km(0.0, 0.0, mp) == pytest.approx(11.13, abs=0.05)


def test_raio_zero_so_contem():
    contem = box(-44.0, -20.0, -43.9, -19.9)
    vizinha = box(-43.8999, -20.0, -43.8, -19.9)  # ~10 m a leste do ponto (que está na borda de `contem`)
    d = distancias_km(-19.95, -43.9, [contem, vizinha])
    assert toca_raio(d[0], 0)
    assert not toca_raio(d[1], 0)
    assert d[1] == pytest.approx(0.0105, abs=0.001)


def test_raio_toca_borda_entra():
    quadrado = box(0.1, -0.05, 0.2, 0.05)
    d = distancia_km(0.0, 0.0, quadrado)
    assert toca_raio(d, d)  # tocar o círculo basta
    assert toca_raio(d, 11.2)
    assert not toca_raio(d, d - 0.01)


def test_distancias_vetorizado_igual_ao_unitario_e_none_vira_nan():
    geoms = [box(0.1, -0.05, 0.2, 0.05), None, Polygon(), box(-0.5, 0.5, -0.4, 0.6)]
    d = distancias_km(0.0, 0.0, geoms)
    assert d[0] == pytest.approx(distancia_km(0.0, 0.0, geoms[0]))
    assert math.isnan(d[1]) and math.isnan(d[2])
    assert d[3] == pytest.approx(distancia_km(0.0, 0.0, geoms[3]))


@pytest.mark.parametrize("lat", [-33.7, -20.0, -5.0, 0.0, 5.2])
@pytest.mark.parametrize("raio", [0.0, 0.5, 80.0, 150.0])
def test_bbox_contem_o_circulo(lat, raio):
    lon = -50.0
    minx, miny, maxx, maxy = bbox_graus(lat, lon, raio)
    assert minx < lon < maxx and miny < lat < maxy
    geod = Geod(ellps="WGS84")
    for azimute in range(0, 360, 5):
        x, y, _ = geod.fwd(lon, lat, azimute, raio * 1000)
        assert minx <= x <= maxx and miny <= y <= maxy, azimute
    # um polígono que toca o círculo cruza a caixa
    x, y, _ = geod.fwd(lon, lat, 45, raio * 1000)
    assert box(minx, miny, maxx, maxy).intersects(Point(x, y))
