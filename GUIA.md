# Guía para leer el dashboard

Esta guía explica qué mide cada variable, cómo leer sus gráficos y cómo se relacionan entre sí. Al final hay notas para usar los datos en modelos econométricos.

## 1. Cómo está organizado

- **Resumen:** último dato de las variables clave, con el cambio contra el dato anterior. Rojo = se movió en la dirección “mala” (más inflación, más dólar, más riesgo país, menos reservas); verde = en la “buena”. Los cuatro gráficos muestran el último año.
- **Diario:** variables de mercado. Botones 1M a Todo para el período; **escala logarítmica** para mirar muchos años de series que crecen con la inflación (en log, misma pendiente = misma tasa de crecimiento).
- **Mensual:** series mensuales, trimestrales y semestrales, más la versión mensual de las diarias.
- **Datos y descargas:** CSV y estado de cada serie (si alguna no se actualizó en la última corrida, aparece en rojo).
- En cada gráfico: pasá el mouse para ver fecha y valor, **Ver tabla** muestra los últimos datos y **CSV** baja la serie completa.

## 2. Las variables, una por una

### Precios
**Inflación mensual e interanual (IPC, INDEC).** La variable madre. La mensual muestra la tendencia reciente; la interanual, el acumulado de 12 meses (tarda en bajar aunque la mensual ya haya bajado). Sale a mediados del mes siguiente.
**Inflación esperada 12 meses (REM, BCRA).** Lo que esperan los analistas. Si la interanual está por encima de la esperada, el mercado cree en la desinflación; si la esperada sube, alerta.

### Cambiario
**Dólar oficial mayorista (A3500), minorista, MEP, CCL y blue.** El mayorista es la referencia del régimen. MEP y CCL son dólares legales que surgen de operar bonos; el blue es el informal.
**Brecha.** Cuánto más caro está cada dólar paralelo que el mayorista, en %. Brecha alta = tensión cambiaria y expectativa de devaluación; brecha cerca de cero = mercado unificado. Históricamente, brechas sobre 50% anticiparon saltos del oficial.
Lectura cruzada: si el dólar sube más rápido que la inflación, el tipo de cambio real se deprecia (más competitividad, más presión sobre precios). Si sube menos, se aprecia (atraso cambiario).

### Sector externo
**Reservas brutas (BCRA).** Los dólares del Banco Central. Suben por compras del BCRA, desembolsos (FMI, organismos, deuda) y encajes; bajan por pagos de deuda e intervención. Las **netas** (descontando swap con China, encajes y deudas de corto plazo) son la medida relevante para el FMI pero no se publican oficialmente: tomá las brutas como techo.
**Riesgo país (EMBI, JP Morgan).** Sobretasa de la deuda argentina sobre los bonos de EE.UU. Debajo de ~500 pb el país puede volver a emitir deuda en mercados internacionales; sobre ~1.500 pb el mercado descuenta riesgo de default.
**Exportaciones, importaciones y saldo comercial (INDEC).** El saldo es la fuente genuina de dólares. Mirá las barras de saldo con la estacionalidad: la cosecha gruesa concentra exportaciones entre abril y julio.
**Soja y petróleo Brent.** Términos de intercambio. Soja alta = más dólares del agro y más retenciones; con el superávit energético de Vaca Muerta, un Brent alto ahora también suma.

### Monetario y financiero
**Tasa de política monetaria y BADLAR.** Costo del dinero en pesos. Desde mediados de 2025 el BCRA no fija una tasa de política explícita: si esa serie deja de actualizarse, la BADLAR es la referencia.
**Tasa real ex ante.** Tasa nominal menos inflación esperada (REM): ((1+i)/(1+πᵉ)−1). Positiva = conviene ahorrar en pesos y frena la demanda de dólares; negativa = incentiva a dolarizarse y al consumo.
**Base monetaria y M2.** Base: dinero emitido por el BCRA. M2: circulante más cuentas a la vista (cuentas corrientes y cajas de ahorro). Mirá su **variación interanual** contra la inflación: si los agregados crecen menos que los precios, la política es contractiva en términos reales.
**Depósitos y préstamos al sector privado.** Profundidad financiera. Préstamos creciendo por encima de la inflación = recuperación del crédito y de la actividad.

### Actividad, empleo y pobreza
**EMAE (INDEC).** Proxy mensual del PBI. La versión desestacionalizada se mira mes contra mes; la original, en variación interanual. Dos trimestres seguidos de caída desestacionalizada = recesión técnica.
**Desocupación (EPH, trimestral)** y **pobreza (EPH, semestral).** Llegan con rezago; son variables de resultado, no de alerta temprana.
**Confianza del consumidor (UTDT).** Anticipa consumo y, en parte, la intención de voto.

### Ingresos
**Salario real (índice de salarios / IPC) y RIPTE real.** Base enero 2017 = 100. Si sube, los salarios le ganan a la inflación. RIPTE cubre solo asalariados registrados estables; el índice de salarios incluye públicos y no registrados.

### Fiscal
**Resultado primario y financiero (Sector Público Nacional), en pesos del último mes.** Primario = ingresos menos gastos sin intereses; financiero = después de intereses. Superávit primario sostenido es el ancla del programa actual: elimina la emisión para financiar al Tesoro. Ojo con la estacionalidad: enero suele dar superávit alto y diciembre déficit (aguinaldo).
**Recaudación real interanual (ARCA).** Termómetro de actividad y de la salud de los ingresos fiscales.
**Deuda pública:** todavía no está incluida porque no hay una serie oficial actualizada con API; se puede sumar desde el boletín trimestral de la Secretaría de Finanzas.

## 3. Cómo se leen juntas (las relaciones clave)

1. **Dólar → precios (pass-through):** saltos del oficial se trasladan a la inflación en 1 a 3 meses.
2. **Tasa real → brecha y dólar:** tasas reales negativas suelen ampliar la brecha; positivas la comprimen.
3. **Fiscal → monetario → inflación:** déficit financiado con emisión expande la base y presiona precios.
4. **Saldo comercial + deuda → reservas → riesgo país:** más dólares en el BCRA bajan la percepción de riesgo.
5. **Salario real ↔ actividad:** el consumo es dos tercios del PBI; salario real y EMAE suelen moverse juntos.

## 4. Notas para modelos econométricos

- **Frecuencias:** `mensual.csv` ya trae todo a frecuencia mensual (diarias promediadas; reservas a fin de mes). Para trimestrales, agregá con promedio o último valor según sea flujo o stock.
- **Series en pesos:** no son estacionarias. Trabajá en logaritmos y diferencias (`Δlog`), o usá las versiones reales e interanuales ya calculadas.
- **Estacionalidad:** las series “originales” (EMAE original, comercio, fiscal, recaudación) tienen estacionalidad marcada: usá dummies mensuales, X-13 o variaciones interanuales.
- **Quiebres estructurales:** IPC con apagón 2007-2015 (el INDEC reconstruyó la serie nacional desde dic-2016); cepo 2011-2015 y 2019-2025; cambio de régimen cambiario en 2025. Considerá dummies o submuestras.
- **Brechas:** existen solo bajo controles cambiarios; fuera de ellos son ruido cercano a cero.
- **Revisión de datos:** INDEC revisa EMAE y comercio. Si corrés modelos en tiempo real, guardá una copia del CSV con la fecha (el historial del repo también guarda cada versión).
