"""Funções de geoprocessamento e identificação de sítio."""

import pickle
from pathlib import Path
from typing import Annotated

import geojson
import geopandas as geopandas
from shapely import STRtree, from_wkb, points
from shapely.geometry import Point

# --------------------------------------------------------------------------------------------------
# Construção das bases de termos municipais e pontos Geonames.
# --------------------------------------------------------------------------------------------------
