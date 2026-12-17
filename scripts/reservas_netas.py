"""Criterio y supuestos para las reservas netas del BCRA. Revisar y actualizar a mano.

Reservas netas (criterio propio) = reservas brutas
    - encajes: dólares de los bancos depositados en el BCRA
    - swap con China (130.000 millones de yuanes, valuado al tipo de cambio del día)
    - repos y otros pagos del BCRA en moneda extranjera que vencen en los próximos 12 meses
    - otros swaps del BCRA (por ejemplo, el del Tesoro de EE.UU. en oct-nov de 2025)
  Los depósitos en dólares del Tesoro en el BCRA NO se restan: son reservas del sector público.

Encajes (fetch.encajes_por_flujo): suma acumulada de la "variación de reservas por efectivo mínimo"
  que el BCRA publica cada día, con el nivel anclado a la "Planilla de Reservas Internacionales y
  Liquidez en Moneda Extranjera" (formato FMI, scripts/nedd.py). La partida "egresos a 1 mes" de la
  planilla junta encajes y depósitos del Tesoro; cada año se usa como ancla el mes en que esos
  depósitos son mínimos. La serie empieza en enero de 2014, con la primera planilla disponible: hacia
  atrás el flujo acumulado se desvía y no hay planillas para anclarlo.

Repos y swaps (desde NEDD_DESDE): dato de fin de mes de la planilla (puntos II.2 y II.3), que se
  mantiene hasta la planilla siguiente. Antes de 2023 la planilla mezcla el swap con los repos, así
  que no se restan repos (la serie histórica sobrestima algo las netas de 2016-2019).

Reservas netas criterio FMI (aproximación, scripts/programa.py) = reservas netas
    + repos (el FMI solo resta pasivos con plazo ORIGINAL menor a un año; los repos del BCRA de
      2025-2026 se tomaron a más de un año y en julio de 2026 se extendieron hasta 2028)
    - desembolsos acumulados del acuerdo de abril de 2025 (deuda del Tesoro con el FMI)
  El FMI además valúa las reservas a "tipos de cambio del programa": el dashboard muestra también la
  serie con el oro al precio del 31/12/2025.
"""

NEDD_DESDE = "2023-01-01"  # desde acá se restan repos y otros swaps según la planilla del BCRA

# Poner True si el BCRA toma un repo u otro pasivo con plazo original menor a un año.
REPOS_EN_RIN_FMI = False

SWAP_CHINA_CNY = 130_000  # millones de yuanes
SWAP_CHINA_DESDE = "2009-04-01"

# Ajustes manuales: pasivos nuevos que todavía no aparecen en la última planilla mensual (por ejemplo,
# un repo tomado este mes). (nombre, fecha de ingreso, fecha de cancelación o None, millones de USD).
# Borrar la fila cuando salga la planilla del mes, porque ahí ya viene incluido.
OTROS_PASIVOS = []
