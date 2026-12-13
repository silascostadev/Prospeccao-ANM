"""Distância da obra até as áreas e caixa de pré-filtro (spec §9, "Raio").

A distância é em linha reta, da obra até a borda mais próxima da área (0 se a obra está dentro),
calculada numa projeção azimutal equidistante (AEQD, elipsoide WGS84) centrada na obra: nela, a
distância do centro a qualquer ponto é a distância geodésica.
"""
from __future__ import annotations

import math
from functools import lru_cache
from typing import Iterable

import numpy as np
import shapely
from pyproj import Transformer

# Tolerância para "toca o círculo": erro de ponto flutuante, muito abaixo de 1 m.
TOLERANCIA_KM = 1e-6

# km por grau de latitude no WGS84: mínimo de 110,574 (equador); o mínimo é o lado seguro.
_KM_POR_GRAU_LAT = 110.574
_KM_POR_GRAU_LON_EQUADOR = 111.320
_MARGEM = 1.10            # +10% sobre a conta esférica
_MARGEM_FIXA_GRAUS = 0.01  # ~1 km: cobre raio 0 e arredondamentos


@lru_cache(maxsize=64)
def _transformador(lat: float, lon: float) -> Transformer:
    aeqd = f"+proj=aeqd +lat_0={lat} +lon_0={lon} +x_0=0 +y_0=0 +ellps=WGS84 +units=m +no_defs"
    return Transformer.from_crs("EPSG:4326", aeqd, always_xy=True)


def _projetar(lat: float, lon: float, geoms: np.ndarray) -> np.ndarray:
    t = _transformador(float(lat), float(lon))

    def f(coords: np.ndarray) -> np.ndarray:
        x, y = t.transform(coords[:, 0], coords[:, 1])
        return np.column_stack([x, y])

    return shapely.transform(geoms, f)


def distancias_km(lat: float, lon: float, geoms: Iterable) -> np.ndarray:
    """Distância (km) da obra a cada geometria, vetorizado. Geometria nula ou vazia dá NaN."""
    arr = np.asarray(list(geoms) if not isinstance(geoms, np.ndarray) else geoms, dtype=object)
    if arr.size == 0:
        return np.empty(0, dtype=float)
    vazias = shapely.is_missing(arr) | shapely.is_empty(arr)
    arr = np.where(vazias, None, arr)
    projetadas = _projetar(lat, lon, arr)
    d = shapely.distance(shapely.Point(0.0, 0.0), projetadas) / 1000.0  # NaN para None
    d = np.where(vazias, np.nan, d)
    return d.astype(float)


def distancia_km(lat: float, lon: float, geom) -> float:
    """Distância (km) da obra (lat, lon) até a borda mais próxima de `geom`; 0 se a obra está dentro."""
    return float(distancias_km(lat, lon, [geom])[0])


def toca_raio(distancia: float, raio_km: float) -> bool:
    """A área entra no raio quando toca o círculo (distância <= raio, com tolerância numérica)."""
    return bool(distancia <= raio_km + TOLERANCIA_KM)  # NaN dá False


def bbox_graus(lat: float, lon: float, raio_km: float) -> tuple[float, float, float, float]:
    """Caixa (min_lon, min_lat, max_lon, max_lat) que contém com folga o círculo do raio.

    Usada só como pré-filtro no SQL (contra minx/miny/maxx/maxy das áreas); o corte exato é feito
    com `distancias_km`. Vale para as latitudes do Brasil (não trata polos nem o antimeridiano).
    """
    dlat = raio_km / _KM_POR_GRAU_LAT * _MARGEM + _MARGEM_FIXA_GRAUS
    lat_extrema = min(89.0, abs(lat) + dlat)  # o grau de longitude é menor na latitude mais afastada
    dlon = raio_km / (_KM_POR_GRAU_LON_EQUADOR * math.cos(math.radians(lat_extrema))) * _MARGEM + _MARGEM_FIXA_GRAUS
    return (lon - dlon, lat - dlat, lon + dlon, lat + dlat)
