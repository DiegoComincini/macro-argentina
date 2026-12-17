"""Datos del programa económico que no tienen una fuente con acceso automático.

Se cargan a mano desde los informes del FMI y los anuncios del BCRA. Revisar después de cada
revisión del acuerdo con el FMI (la próxima, la cuarta, se evalúa con datos a diciembre de 2026)
y cuando el BCRA cambie su programa monetario o cambiario.
Última actualización: 17/12/2026.
"""

# ---------------------------------------------------------------------------------------------
# Desembolsos del acuerdo de Facilidades Extendidas (EFF) de abril de 2025, en millones de USD.
# Son deuda del Tesoro con el FMI. El criterio de reservas netas del FMI resta los desembolsos
# netos acumulados de este programa, así que las RIN "criterio FMI" bajan con cada desembolso.
# Agregar una fila cuando se acredite el próximo (la cuarta revisión evalúa las metas de dic-2026).
DESEMBOLSOS_FMI = [
    ("2025-04-15", 12_000, "Desembolso inicial del EFF (abril de 2025)"),
    ("2025-08-04", 2_000, "Primera revisión (aprobada el 31/7/2025)"),
    ("2026-05-26", 1_000, "Segunda revisión (aprobada el 21/5/2026)"),
    ("2026-12-17", 900, "Tercera revisión (aprobada el 15/12/2026; DEG 600 M)"),
]

# Fecha de referencia del objetivo de reservas de 2026: la variación de las RIN se mide desde acá.
RIN_BASE_FECHA = "2025-12-31"
# Objetivo del programa para 2026: aumento de las RIN de al menos US$ 8.000 M en el año
# (FMI, informe de la segunda revisión, mayo de 2026). Medido a tipos de cambio del programa.
RIN_OBJETIVO_2026 = 8_000

# Meta fiscal 2026: resultado primario del Gobierno federal, billones de pesos (1,4% del PBI).
PRIMARIO_OBJETIVO_2026 = 16.26

# Programa de compras de divisas del BCRA para 2026 (anuncio de diciembre de 2025):
# escenario base de US$ 10.000 M, hasta US$ 17.000 M si crece la demanda de dinero.
COMPRAS_BCRA_2026 = {"base": 10_000, "alto": 17_000}

# Metas del acuerdo con el FMI.
# estado: "cumplida" | "incumplida" | "en curso" | "sin dato"
# seguimiento: clave de una serie del dashboard que permite seguir la meta (opcional).
METAS_FMI = [
    dict(meta="Reservas internacionales netas (RIN): piso de la variación acumulada",
         periodo="Diciembre 2025", objetivo="Meta original del acuerdo",
         resultado="Incumplida por unos US$ 10.000 M (a tipos de cambio del programa)",
         estado="incumplida", fuente="FMI, informe de la 2.ª revisión (mayo 2026)"),
    dict(meta="Reservas internacionales netas (RIN): piso de la variación acumulada desde fin de 2024",
         periodo="Junio 2026", objetivo="−US$ 8.600 M (meta recortada en la 2.ª revisión)",
         resultado="−US$ 3.111 M: sobrecumplida por unos US$ 5.500 M",
         estado="cumplida", fuente="3.ª revisión, aprobada por el Directorio el 15/12/2026"),
    dict(meta="Resultado primario del Gobierno federal: piso acumulado en el año",
         periodo="Junio 2026", objetivo="$ 6,86 billones (recortada desde $ 8,46 billones)",
         resultado="$ 6,29 billones (0,6% del PBI): incumplida, el FMI otorgó dispensa (waiver)",
         estado="incumplida", fuente="3.ª revisión, aprobada por el Directorio el 15/12/2026"),
    dict(meta="Reservas internacionales netas (RIN): aumento en 2026",
         periodo="Diciembre 2026", objetivo="Al menos +US$ 8.000 M desde el 31/12/2025",
         resultado="", estado="en curso", seguimiento="rin_fmi_var",
         fuente="FMI, 2.ª revisión (mayo 2026); se evalúa en la 4.ª revisión"),
    dict(meta="Resultado primario del Gobierno federal: piso acumulado en el año",
         periodo="Diciembre 2026", objetivo="$ 16,26 billones (1,4% del PBI)",
         resultado="", estado="en curso", seguimiento="primario_acum_anio",
         fuente="Programa 2026 según la 3.ª revisión"),
    dict(meta="Financiamiento del BCRA al Tesoro (adelantos transitorios y giro de utilidades)",
         periodo="Continua", objetivo="Cero",
         resultado="Sin asistencia del BCRA al Tesoro", estado="cumplida",
         fuente="FMI; BCRA (factores de explicación de la base monetaria)"),
    dict(meta="Atrasos en pagos de deuda externa",
         periodo="Continua", objetivo="Cero", resultado="Sin atrasos", estado="cumplida",
         fuente="FMI"),
]

# Régimen cambiario (para el texto del dashboard)
BANDAS_TEXTO = (
    "Desde el 14/4/2025 el dólar mayorista flota entre un piso y un techo. Empezaron en $1.000 y $1.400 "
    "y se abrieron 1% por mes hasta diciembre de 2025. Desde enero de 2026 el techo sube y el piso baja "
    "cada mes al ritmo de la última inflación mensual publicada por el INDEC (la de dos meses antes). "
    "El BCRA vende dólares si el tipo de cambio toca el techo y compra si toca el piso; dentro de la "
    "banda compra reservas en el mercado (programa de acumulación de 2026)."
)
