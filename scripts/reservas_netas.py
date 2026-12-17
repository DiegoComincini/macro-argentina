"""Supuestos para estimar las reservas netas del BCRA. Revisar y actualizar a mano.

Reservas netas = reservas brutas
                 - encajes en dólares de los bancos en el BCRA
                 - swap con China (130.000 millones de yuanes, valuado al tipo de cambio del día)
                 - otros pasivos de corto plazo en moneda extranjera (tabla de abajo)

Encajes: el BCRA no publica el stock de encajes en dólares en su API. Se estima como
una proporción (COEF_ENCAJES) de los depósitos en dólares totales (sector privado y
público, dato mensual del BCRA). Para los días posteriores al último dato de depósitos
se suma la "variación de reservas por efectivo mínimo" que el BCRA publica a diario.
COEF_ENCAJES es un supuesto: ajustalo si tenés un dato oficial o de consultoras.

Otros pasivos: cada fila es un préstamo que entra en las reservas brutas pero que el
BCRA debe devolver. Se resta desde la fecha de ingreso hasta la de cancelación.
Agregá o cerrá filas cuando haya novedades (repos con bancos, uso del swap con el Tesoro
de EE.UU., préstamos de organismos de corto plazo, etc.).
"""

COEF_ENCAJES = 0.40  # encajes en el BCRA / depósitos en dólares totales (supuesto)

SWAP_CHINA_CNY = 130_000  # millones de yuanes
SWAP_CHINA_DESDE = "2009-04-01"

# (nombre, fecha de ingreso, fecha de cancelación o None si sigue vigente, millones de USD)
OTROS_PASIVOS = [
    ("Repo BCRA con bancos internacionales (ene-2025)", "2025-01-03", None, 1_000),
    ("Repo BCRA con bancos internacionales (jun-2025)", "2025-06-11", None, 2_000),
]
