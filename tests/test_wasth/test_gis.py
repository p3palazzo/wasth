"""Testes do geoprocessamento."""

import pytest

from wasth.core import gis


@pytest.fixture
def valid_point() -> tuple[float, float]:
    """Localização da fazenda Malhada Vermelha, Acari, RN."""
    lat = -6.487795049446586
    lon = -36.60386321586019
    return (lat, lon)


@pytest.fixture
def valid_polygon():
    pass


@pytest.fixture
def geonameid_acari() -> str:
    return "geonames:3408360"


def test_point_within_poly(valid_point) -> None:
    """Averigua que a faz. Malhada Vermelha fica dentro do polígono do município de Acari."""
    pass


def test_point_near_place(valid_point) -> None:
    """Averigua que o sítio de referência para a faz. Malhada Vermelha é a sede municipal de Acari."""
    pass


def test_get_geonames_from_place() -> None:
    """Averigua que o geonames ID foi recuperado corretamente a partir do georreferenciamento."""
    pass
