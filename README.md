# Dashboard Macro Argentina

Seguimiento diario y mensual de las principales variables macroeconómicas de Argentina, con datos oficiales que se actualizan solos y una base histórica en CSV lista para Excel, R, Python o Stata.

- **Dashboard:** https://diegocomincini.github.io/macro-argentina/
- **Cómo leer cada variable:** [GUIA.md](GUIA.md)

## Cómo funciona (sin tocar nada)

1. Dos veces por día (9:30 y 19:30, hora argentina) GitHub corre el script `scripts/fetch.py` en sus servidores.
2. El script baja los datos de BCRA, INDEC (directo y vía datos.gob.ar), Ministerio de Economía, DNRPA, argentinadatos/dolarapi y Yahoo Finance.
3. Guarda todo en `docs/data/` y la página del dashboard se actualiza sola.
4. Si una fuente falla un día, se conserva la historia ya guardada y se reintenta en la próxima corrida.

Nada de esto consume tokens de Claude ni cuesta plata: usa la capa gratuita de GitHub.

## Uso diario

| Quiero… | Hago… |
|---|---|
| Mirar el tablero | Abro el link del dashboard (lo puedo guardar en favoritos o en el celular). |
| Bajar los datos para un modelo | Pestaña **Datos y descargas** del dashboard, o la carpeta [`docs/data`](docs/data) del repo. |
| Forzar una actualización ya | Pestaña **Actions** del repo → **Actualizar datos** → **Run workflow**. |
| Ver si algo falló | Pestaña **Actions**: tilde verde = OK, cruz roja = falló. En el dashboard, “Datos y descargas” marca qué serie no se actualizó. |

## Los archivos de datos

| Archivo | Contenido |
|---|---|
| `docs/data/diario.csv` | Series diarias (dólares, brechas, reservas brutas y netas, riesgo país, tasas, agregados, crédito, plazos fijos, FCI, acciones, bonos, commodities). Una fila por día hábil, una columna por variable. |
| `docs/data/mensual.csv` | Series mensuales + promedio mensual de las diarias (reservas: fin de mes) + variables calculadas (inflación m/m e i.a., salario real, tasa real, resultado fiscal en pesos constantes, variaciones interanuales). Las trimestrales y semestrales aparecen en el primer mes del período. |
| `docs/data/catalogo.csv` | Diccionario: nombre, unidad, frecuencia, fuente y último dato de cada columna. |
| `docs/data/series/<clave>.csv` | Historia completa de cada serie por separado. |

Links directos para leer los datos desde código (siempre la última versión):

```python
import pandas as pd
base = "https://diegocomincini.github.io/macro-argentina/data/"
d = pd.read_csv(base + "diario.csv", parse_dates=["fecha"], index_col="fecha")
m = pd.read_csv(base + "mensual.csv", parse_dates=["mes"], index_col="mes")
```

```r
m <- read.csv("https://diegocomincini.github.io/macro-argentina/data/mensual.csv")
```

En Stata: `import delimited "https://diegocomincini.github.io/macro-argentina/data/mensual.csv", clear`.
En Excel: Datos → Desde la web → pegar el link del CSV (después “Actualizar todo” trae lo nuevo).

## Agregar o cambiar una variable

Todas las variables están en [`scripts/indicadores.py`](scripts/indicadores.py), una por bloque. Para sumar una serie de datos.gob.ar:

1. Buscala en https://datos.gob.ar/series o corré **Actions → Descubrir series (diagnóstico)** con un texto de búsqueda: el resultado lista los IDs.
2. Copiá un bloque existente en `indicadores.py`, cambiá `clave`, `nombre`, `unidad`, `freq` y el ID en `args`.
3. Guardá el cambio (en GitHub: lápiz ✏️ → **Commit changes**). En la próxima corrida aparece en los CSV.
4. Para que tenga gráfico, sumala a la lista `DIARIO` o `MENSUAL` en `docs/index.html`.

O pedíselo a Claude en el proyecto: es un cambio chico.

## Estructura

```
scripts/fetch.py             descarga, cálculo de derivadas y armado de archivos
scripts/indicadores.py       catálogo de variables (fuente, ID, unidad, descripción)
scripts/reservas_netas.py    criterio y supuestos de las reservas netas (encajes, swap, repos)
scripts/nedd.py              lee la planilla mensual de reservas y liquidez del BCRA (PDF, formato FMI)
scripts/consumo.py           indicador de consumo privado, consumo online y patentamientos
scripts/desestacionalizar.py X-13ARIMA-SEATS (con STL de respaldo) y tasas 3m/3m anualizadas
scripts/programa.py          metas y desembolsos del FMI, objetivos del programa (se carga a mano)
scripts/discover.py          herramienta para buscar IDs de series
docs/index.html              el dashboard (GitHub Pages)
docs/data/                   los datos (CSV y JSON); nedd.csv guarda las planillas ya leídas
.github/workflows/           las tareas automáticas
```

## Qué hay que actualizar a mano

Casi todo se actualiza solo. Hay dos cosas que se cargan a mano.

**Una vez por trimestre, en `scripts/consumo.py`:** sumar una línea a `MELI_GMV` con el crecimiento del GMV de Mercado Libre en Argentina. Está en su comunicado de resultados (https://investor.mercadolibre.com), como “FX-neutral GMV”. El próximo sale el 24 de febrero de 2027 (fecha provisoria). El indicador de consumo no depende de ese número.

**Después de cada revisión del acuerdo con el FMI, en `scripts/programa.py`** (unos minutos):

- `DESEMBOLSOS_FMI`: agregar una fila con la fecha y el monto de cada desembolso nuevo.
- `METAS_FMI`: cargar el resultado oficial y el estado de cada meta, y sumar las metas nuevas.
- `RIN_OBJETIVO_2026`, `PRIMARIO_OBJETIVO_2026`, `COMPRAS_BCRA_2026`: objetivos del año (cambiarlos en enero de 2027).

Si el BCRA toma un repo u otro pasivo en el mes, se puede cargar en `OTROS_PASIVOS` de `scripts/reservas_netas.py` hasta que salga la planilla mensual. O pedíselo a Claude en el proyecto.
