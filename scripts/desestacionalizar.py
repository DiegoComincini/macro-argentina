"""Desestacionalización de series mensuales y tasas anualizadas.

Método: X-13ARIMA-SEATS, el programa de la Oficina del Censo de EE.UU. que usan el INDEC y la
mayoría de las consultoras, a través de statsmodels. El workflow descarga el ejecutable y deja
su carpeta en la variable de entorno X13PATH. Si no está disponible (por ejemplo, al correr el
script en otra máquina), se usa STL robusto (descomposición estacional por regresión local), que
da resultados muy parecidos. La columna "metodo_desestacionalizacion" del catálogo dice cuál se usó.

Las series positivas se ajustan en logaritmos (estacionalidad multiplicativa).
"""
from __future__ import annotations

import os
import warnings

import numpy as np
import pandas as pd

E = pd.Series(dtype="float64")


def _x13(s: pd.Series) -> pd.Series:
    from statsmodels.tsa.x13 import x13_arima_analysis

    path = os.environ.get("X13PATH")
    if not path:
        raise RuntimeError("X13PATH no definido")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        res = x13_arima_analysis(s, x12path=path, outlier=True, trading=False, log=bool((s > 0).all()) or None)
    return res.seasadj.astype("float64")


def _stl(s: pd.Series) -> pd.Series:
    from statsmodels.tsa.seasonal import STL

    pos = bool((s > 0).all())
    y = np.log(s) if pos else s
    res = STL(y, period=12, robust=True).fit()
    sa = y - res.seasonal
    return np.exp(sa) if pos else sa


def _stl_precios(s: pd.Series) -> pd.Series:
    """Índices de precios: STL sobre la inflación mensual (en vez del nivel), porque con cambios grandes
    en la tasa de inflación (2023-2024) el nivel en logaritmos atribuye parte de la tendencia a la
    estacionalidad. Después se reconstruye el índice con las tasas sin estacionalidad."""
    from statsmodels.tsa.seasonal import STL

    r = s.pct_change().dropna()
    res = STL(r, period=12, robust=True, seasonal=13).fit()
    r_sa = r - res.seasonal
    return pd.concat([s.iloc[:1], (1 + r_sa).cumprod() * s.iloc[0]])


def ajustar(s: pd.Series, desde: str = "2004-01-01", tipo: str = "nivel") -> tuple[pd.Series, str]:
    """Serie mensual (índice de inicio de mes) -> (serie sin estacionalidad, método usado).
    tipo="precio" para índices de precios (cambia solo el método alternativo STL)."""
    s = s.dropna()
    s = s[s.index >= desde]
    if len(s) < 48:
        return E, ""
    s = s.asfreq("MS").interpolate(limit_area="inside").dropna()
    try:
        return _x13(s), "X-13ARIMA-SEATS"
    except Exception as e:  # noqa: BLE001
        print(f"    X-13 no disponible para {s.name}: {str(e)[:120]}. Se usa STL.")
    return (_stl_precios(s) if tipo == "precio" else _stl(s)), "STL"


def var_anualizada_3m(sa: pd.Series) -> pd.Series:
    """Precios: variación de los últimos 3 meses, anualizada: (P_t / P_t-3)^4 - 1."""
    return (((sa / sa.shift(3)) ** 4 - 1) * 100).dropna()


def tasa_3m3m(sa: pd.Series) -> pd.Series:
    """Actividad: promedio de los últimos 3 meses contra los 3 anteriores, anualizado."""
    q = sa.rolling(3).mean()
    return (((q / q.shift(3)) ** 4 - 1) * 100).dropna()
