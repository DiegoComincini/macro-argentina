"""Criterio y supuestos para las reservas netas del BCRA. Revisar y actualizar a mano.

Reservas netas (criterio propio) = reservas brutas
    - encajes en dólares de los bancos en el BCRA y otros depósitos a la vista
    - swap con China (130.000 millones de yuanes, valuado al tipo de cambio del día)
    - otros pasivos en moneda extranjera del BCRA que vencen en menos de un año (repos con bancos,
      BOPREAL y préstamos que vencen en los próximos 12 meses, otros swaps)

Fuente de los pasivos:
  * Desde 2024 (NEDD_DESDE): la "Planilla de Reservas Internacionales y Liquidez en Moneda
    Extranjera" que el BCRA publica cada mes con el formato del FMI (scripts/nedd.py). Da el dato
    oficial de fin de mes. Entre una planilla y la siguiente, los encajes se actualizan día a día con
    la "variación de reservas por efectivo mínimo" y el swap con el tipo de cambio del yuan.
  * Antes de 2024: los encajes se estiman como COEF_ENCAJES por los depósitos privados en dólares.

Reservas netas criterio FMI (aproximación) = reservas netas
    - desembolsos netos acumulados del acuerdo de abril de 2025 (scripts/programa.py)
  El FMI además valúa las reservas a "tipos de cambio del programa" (precio del oro y monedas fijos
  al 31/12/2025). El dashboard muestra también la serie sin el efecto del precio del oro.
"""

COEF_ENCAJES = 0.40  # encajes en el BCRA / depósitos privados en dólares (solo hasta 2023)
NEDD_DESDE = "2024-01-01"  # desde acá se usan los pasivos de la planilla del BCRA

SWAP_CHINA_CNY = 130_000  # millones de yuanes
SWAP_CHINA_DESDE = "2009-04-01"

# Ajustes manuales: pasivos nuevos que todavía no aparecen en la última planilla mensual (por ejemplo,
# un repo tomado este mes). (nombre, fecha de ingreso, fecha de cancelación o None, millones de USD).
# Borrar la fila cuando salga la planilla del mes, porque ahí ya viene incluido.
OTROS_PASIVOS = []
