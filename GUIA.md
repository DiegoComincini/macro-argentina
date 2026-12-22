# Guía para leer el dashboard

Esta guía explica qué mide cada variable, cómo leer sus gráficos y cómo se relacionan entre sí. Al final hay notas para usar los datos en modelos econométricos.

## 1. Cómo está organizado

- **Resumen:** último dato de las variables clave, con el cambio contra el dato anterior y una minicurva con la tendencia reciente. Rojo = se movió en la dirección “mala” (más inflación, más dólar, más riesgo país, menos reservas); verde = en la “buena”.
- **Secciones temáticas:** Cambiario, Reservas, Programa y FMI, Precios, Actividad y empleo, Consumo, Ahorro, Inversión real, Inversión financiera, Dinero y tasas, Fiscal, Deuda y Sector externo.
- **Vista Diaria / Mensual:** en la diaria las variables de mercado se ven día a día; en la mensual, como promedio del mes (o fin de mes en los stocks). Las series mensuales, trimestrales y semestrales se ven igual en las dos vistas; la etiqueta de cada gráfico indica su frecuencia.
- **Período y escala logarítmica:** botones 1M a Todo; la escala log sirve para mirar muchos años de series que crecen con la inflación (en log, misma pendiente = misma tasa de crecimiento).
- **Barras de variaciones:** azul = positivo, naranja = negativo.
- **Datos y descargas:** CSV y estado de cada serie (si alguna no se actualizó en la última corrida, aparece en rojo).
- En cada gráfico: pasá el mouse para ver fecha y valor, **Ver tabla** muestra los últimos datos y **CSV** baja la serie completa.

## 2. Las variables, una por una

### Precios
**Inflación mensual e interanual (IPC, INDEC).** La variable madre. La mensual muestra la tendencia reciente; la interanual, el acumulado de 12 meses (tarda en bajar aunque la mensual ya haya bajado). Sale a mediados del mes siguiente.
**Inflación esperada 12 meses (REM, BCRA).** Lo que esperan los analistas. Si la interanual está por encima de la esperada, el mercado cree en la desinflación; si la esperada sube, alerta.
**Núcleo, regulados y estacionales (INDEC).** Se bajan directo del CSV del INDEC (`serie_ipc_divisiones.csv`, región Nacional), que se actualiza el mismo día del dato.
- *Núcleo:* excluye regulados y estacionales. Es la mejor medida de la tendencia y la que responde a la política monetaria y al tipo de cambio.
- *Regulados:* tarifas de luz, gas y agua, combustibles, transporte público, prepagas, cigarrillos y educación formal. Suben por decisión del Estado: cuando van por encima de la núcleo hay corrección de tarifas.
- *Estacionales:* frutas, verduras, ropa exterior, turismo. Son volátiles; no hay que leer tendencia en un solo mes.
- *Bienes y servicios:* los servicios suelen ir por encima mientras se corrigen precios relativos atrasados.
**Inflación desestacionalizada y de 3 meses anualizada.** La desestacionalizada saca el efecto de la época del año (marzo sube por educación, el invierno por ropa y turismo). La de 3 meses anualizada es (IPC s.e. hoy / IPC s.e. hace 3 meses)⁴ − 1: muestra hacia dónde va la inflación mucho antes que la interanual. Si está por debajo de la interanual, la inflación viene bajando.

### Desestacionalización (criterio)
- **Método:** X-13ARIMA-SEATS, el programa de la Oficina del Censo de EE.UU. que usan el INDEC y las consultoras, corrido con `statsmodels` (detección automática de outliers y del modelo ARIMA, logaritmos para series positivas). El workflow descarga el ejecutable en cada corrida; si la descarga fallara, se usa STL robusto como respaldo. El catálogo (`catalogo.csv`, columna *descripcion*) dice qué método se usó.
- **Qué series:** IPC general y núcleo; ISAC, recaudación real, exportaciones e importaciones. Para EMAE, IPI y supermercados se usa la serie desestacionalizada que ya publica el INDEC.
- **3 meses contra 3 meses, anualizado (actividad):** promedio de los últimos 3 meses sobre el de los 3 anteriores, elevado a la 4. Es la medida estándar para ver cambios de tendencia de la actividad sin esperar 12 meses.
- **Cuidado:** los últimos datos de una serie desestacionalizada se revisan cuando llegan meses nuevos (es normal en X-13). Para modelos, re-estimá con la serie completa.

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
**EMAE (INDEC).** Proxy mensual del PBI. La versión desestacionalizada se mira mes contra mes; la original, en variación interanual. Dos trimestres seguidos de caída desestacionalizada = recesión técnica. El **3 meses contra 3 meses anualizado** (sobre la serie s.e. del INDEC) filtra el ruido del dato mensual y marca los cambios de tendencia antes que la interanual.
**Desocupación (EPH, trimestral)** y **pobreza (EPH, semestral).** Llegan con rezago; son variables de resultado, no de alerta temprana.
**Confianza del consumidor (UTDT).** Anticipa consumo y, en parte, la intención de voto.

### Ingresos
**Salario real (índice de salarios / IPC) y RIPTE real.** Base enero 2017 = 100. Si sube, los salarios le ganan a la inflación. RIPTE cubre solo asalariados registrados estables; el índice de salarios incluye públicos y no registrados.

### Fiscal
**Resultado primario y financiero (Sector Público Nacional), en pesos del último mes.** Primario = ingresos menos gastos sin intereses; financiero = después de intereses. Superávit primario sostenido es el ancla del programa actual: elimina la emisión para financiar al Tesoro. Ojo con la estacionalidad: enero suele dar superávit alto y diciembre déficit (aguinaldo).
**Recaudación real interanual (ARCA).** Termómetro de actividad y de la salud de los ingresos fiscales.
**Resultado primario acumulado en el año:** suma desde enero; es la variable de la meta fiscal del acuerdo con el FMI.
**Recaudación real desestacionalizada y 3m/3m:** permite ver la tendencia mes a mes sin la estacionalidad de Ganancias (mayo) y el aguinaldo.

### Reservas netas: criterio propio y criterio FMI
**Criterio propio:** Reservas netas = Brutas − Encajes − Swap con China − Repos y pagos del BCRA a 12 meses − Otros swaps.
- **Fuente de los pasivos:** la *Planilla de Reservas Internacionales y Liquidez en Moneda Extranjera* que el BCRA publica todos los meses con el formato del FMI (NEDD/SDDS). Se baja y se lee automáticamente (`scripts/nedd.py`, tabla completa en `docs/data/nedd.csv`, desde 2014; faltan jul-2023 a may-2024, que no están en el sitio del BCRA). Da el dato oficial de fin de mes con unas 4 a 6 semanas de rezago.
- **Encajes (dólares de los bancos en el BCRA):** el BCRA publica cada día la variación de reservas por “efectivo mínimo”. Su suma acumulada da la serie diaria y el nivel se ancla a la planilla. La partida “egresos a 1 mes” de la planilla junta los encajes con los depósitos en dólares del Tesoro en el BCRA, así que cada año se ancla en el mes en que la planilla queda más cerca del flujo acumulado (cuando los depósitos del Tesoro son mínimos), con un piso móvil de tres años, y entre anclas se interpola. **La serie empieza en enero de 2014:** antes no hay planillas para anclarla y el flujo acumulado se desvía.
- **Swap con China:** 130.000 millones de yuanes al tipo de cambio del día, completo (no es de libre disponibilidad).
- **Repos y otros pagos del BCRA a 12 meses:** planilla, punto II.3, desde 2023 (antes la planilla los mezcla con el swap). Es un criterio de **plazo residual**: cuando en julio de 2026 el BCRA extendió sus repos (USD 6.000 M) hasta 2028, dejaron de restarse y las netas subieron.
- **Otros swaps:** si la planilla muestra contratos a término además del swap con China (como el swap con el Tesoro de EE.UU. de oct-nov de 2025, USD 2.500 M), se restan.
- **No se restan:** los depósitos en dólares del Tesoro en el BCRA (son reservas del sector público; el FMI también las cuenta) ni los BOPREAL y repos que vencen a más de 12 meses (se ven en Deuda).
- Si el BCRA toma un pasivo nuevo en el mes (por ejemplo, un repo), se puede cargar a mano en `OTROS_PASIVOS` de `scripts/reservas_netas.py` hasta que salga la planilla.
- Control: a fin de 2025 da USD +3.300 M. El IERAL estimaba +540 M a principios de diciembre de 2025, todavía con los USD 2.500 M del swap con EE.UU., que se canceló antes de fin de año.

**Criterio FMI (aproximación):** RIN = Reservas netas + repos de plazo original mayor a un año − desembolsos acumulados del acuerdo de abril de 2025 (USD 12.000 M en abril de 2025, 2.000 M en agosto de 2025, 1.000 M en mayo de 2026 y 900 M en diciembre de 2026; la lista está en `scripts/programa.py`). El FMI resta las deudas del BCRA en moneda extranjera con **plazo original** menor a un año y lo que el Tesoro le debe por el programa vigente. Los repos del BCRA de 2025 y 2026 se tomaron a más de un año (el de enero de 2026, a 372 días), así que no se restan. Si el BCRA toma un pasivo a menos de un año, poner `REPOS_EN_RIN_FMI = True` en `scripts/reservas_netas.py`.
- El FMI mide las reservas a **tipos de cambio del programa** (oro y monedas a precios fijos). El dashboard muestra también la serie con el oro al precio del 31/12/2025, que es la que se usa para seguir la meta de 2026. No aplica los *ajustadores* del programa (por ejemplo, por emisiones de deuda o desembolsos de otros organismos), así que puede diferir del número oficial.
- Control: la variación en 2026 da unos +USD 5.600 M a fin de junio y casi nada entre julio y noviembre, en línea con el seguimiento de Equilibra (+6.500 M en el primer semestre y estable hasta noviembre). Otras consultoras (por ejemplo, GERES: +10.400 M a principios de diciembre) usan supuestos distintos; las diferencias entre estimaciones privadas son de varios miles de millones.

**Posición en futuros:** sección IV de la misma planilla: contratos de dólar futuro y forwards del BCRA que se liquidan en pesos. No cambian las reservas, pero una posición vendida grande es un compromiso que se paga con emisión si el dólar sube (en 2015 llegó a USD 15.000 M; en 2026 es casi cero). La serie “RIN criterio FMI ajustadas por futuros” le resta la posición vendida.

### Consumo
**Indicador de consumo privado (mensual).** Estima la variación interanual del consumo privado antes de que el INDEC la publique:
1. *Pagos reales:* tarjetas de crédito, débito y prepagas, QR interoperable y extracciones de efectivo (BCRA, informe de pagos minoristas), divididos por el IPC.
2. Se toma su variación interanual en los últimos tres meses.
3. Una recta la lleva a la escala del dato oficial: Indicador = 6,3 + 0,56 × pagos reales (coeficientes de diciembre de 2026, estimados por MCO con los trimestres desde 2022). Se recalcula sola con cada dato nuevo del INDEC.

Los pagos de un mes salen unos 58 días después. El consumo del INDEC sale unos 80 días después de terminado el trimestre.

**Qué tan válido es.** Cada trimestre desde 2024 se estimó con la recta de los trimestres anteriores y se comparó con el INDEC. A diciembre de 2026:
- Correlación de 0,92 en 19 trimestres. Sin los dos primeros de 2024, los de la recesión, es 0,88.
- Error típico (RMSE) de 2,0 puntos. Suponer que el consumo no cambió desde el último dato da 2,7.
- Acierta si el consumo acelera o frena en 9 de 11 trimestres. Esa referencia simple acierta en 10.
- Mercado Libre solo tiene un error de 7,0 puntos y los supermercados online, de 7,3.

La tabla completa está en la sección Consumo del dashboard y se recalcula en cada corrida.

**Límites, sobre todo para modelos:**
- Con 11 trimestres, la ventaja sobre la referencia simple no es estadísticamente significativa (Diebold-Mariano, t = −1,0).
- Se eligió entre unas doce series candidatas, así que el error a futuro puede ser algo mayor que el de la prueba.
- La prueba usa los datos como están publicados hoy, no como salieron en su momento.
- La recta no sirve antes de 2022: en 2019 la constante era −4,3, y si se incluye la pandemia el R² cae a 0,02.
- Sirve para la variación interanual. Contra el trimestre anterior casi no mejora a suponer que no hubo cambio.
- En `consumo_ind_q`, 2022 y 2023 usan la recta de esos mismos dos años. Para evaluar fuera de muestra, usá desde 2024.
- No ve las transferencias a un alias ni los pagos entre cuentas de una misma billetera.

**Quiebre de agosto de 2026.** Desde ese mes el BCRA toma los datos de tarjetas de otro régimen informativo (Com. A 8310). Las compras con débito subieron 21% real de julio a agosto, cuando en los nueve años anteriores habían bajado entre 8% y 22%. Los otros medios de pago no muestran un salto así. El indicador divide el débito desde agosto por 1,34, que es la diferencia con la mediana de los años anteriores. Sin esa corrección, el tercer trimestre de 2026 daba +2,8% en lugar de +0,4%; el INDEC informó −0,8%. `pagos_debito` tiene el dato original y `compras_debito_real`, el corregido.

**Consumo online.** Ventas de Mercado Libre en Argentina (GMV de sus resultados trimestrales), ventas online de supermercados (INDEC, todas las cadenas) y compras por internet con tarjeta de crédito (BCRA, desde 2024). Muestran el cambio de canal, no el consumo total: en el cuarto trimestre de 2023 las ventas reales de Mercado Libre crecieron 23% y el consumo privado cayó 2%.

**Patentamientos (DNRPA).** Autos y motos 0 km inscriptos en todo el país. Son bienes durables, muy sensibles al crédito y al dólar.

**Consumo privado (Cuentas Nacionales, trimestral).** El dato oficial. `consumo_const` está a precios de 2004 y `consumo_const_sa`, desestacionalizado: son los que conviene usar en modelos. `consumo_privado_real_ia` es una aproximación más vieja, deflactada con el IPC.

**Ventas en supermercados y mayoristas (INDEC, a precios constantes).** Consumo masivo; se leen en variación interanual. La serie desestacionalizada de supermercados permite ver el mes contra mes.

**Crédito al consumo (préstamos personales + tarjetas, BCRA).** En términos reales: si crece, el consumo se está financiando con deuda.

### Ahorro
**Tasa real de plazo fijo:** TEA del plazo fijo a 30 días contra la inflación esperada (REM). Positiva = el plazo fijo le gana a la inflación esperada.
**Plazos fijos privados y FCI money market en pesos de hoy:** dónde se ubica la liquidez en pesos. Si caen en términos reales y sube la compra de dólares, hay dolarización.
**Depósitos en dólares y formación de activos externos (FAE):** la dolarización del ahorro dentro y fuera del sistema. En la FAE, los valores negativos son compras netas de dólares.
La **tasa de ahorro nacional** de Cuentas Nacionales no está incluida porque su serie en datos.gob.ar está vacía.

### Inversión real
**ISAC (construcción) e IPI manufacturero (INDEC):** los mejores indicadores mensuales de inversión y actividad industrial.
**Importaciones de bienes de capital:** maquinaria y equipos; anticipa la inversión productiva.
**Formación bruta de capital fijo (trimestral):** el dato de Cuentas Nacionales, deflactado con el IPC como aproximación.

### Inversión financiera
**Acciones:** el ETF ARGT (acciones argentinas cotizando en Nueva York, en dólares) se actualiza todos los días. El Merval tiene historia hasta abril de 2024 en los CSV, pero ninguna fuente gratuita con acceso automático lo publica hoy.
**Bonos GD30 y AL30 en dólares:** precio por cada 100 de valor nominal. Suben cuando baja el riesgo país; los saltos hacia abajo de enero y julio son pagos de cupón y amortización. La diferencia entre ambos refleja la prima por legislación (Nueva York vs. Argentina).
**Préstamos hipotecarios:** su crecimiento real muestra la vuelta del crédito de largo plazo.

### Programa y FMI
**Metas del acuerdo con el FMI.** Tabla con cada meta (reservas netas, resultado primario, financiamiento del BCRA al Tesoro, atrasos), el objetivo, el resultado oficial y su estado. Las metas y resultados oficiales **no tienen fuente automática**: salen de los informes de revisión del FMI y se cargan a mano en `scripts/programa.py` (unos minutos después de cada revisión). Para las metas en curso, el dashboard calcula un seguimiento propio con sus datos:
- *Reservas:* variación de las RIN criterio FMI (oro a precio del programa) desde el 31/12/2025, contra el objetivo de al menos +USD 8.000 M en 2026.
- *Fiscal:* resultado primario acumulado en el año (IMIG), contra $16,26 billones (1,4% del PBI).
**Bandas cambiarias.** Piso y techo oficiales desde el Excel del BCRA (automático). Desde enero de 2026 se mueven cada mes con la inflación de dos meses antes. El “margen hasta el techo” dice cuánto puede subir el mayorista antes de que el BCRA tenga que vender.
**Compras del BCRA.** Variación de reservas por compra de divisas (BCRA, diaria). Se muestra el acumulado del año contra el programa de compras de 2026 (USD 10.000 M en el escenario base y hasta 17.000 M).

### Deuda
**Vencimientos en moneda extranjera de los próximos 12 meses (Gobierno central).** Capital e intereses que vencen en el próximo mes, de 1 a 3 meses y de 3 a 12 meses, según la planilla de liquidez del BCRA de cada fin de mes (automático, mensual).
**Cobertura:** reservas netas / vencimientos del Gobierno a 12 meses. Menor a 1 significa que las reservas netas no alcanzan para pagar el próximo año sin refinanciar o conseguir dólares nuevos.
**Pagos del BCRA a 12 meses:** repos, BOPREAL y préstamos del BCRA que vencen en el próximo año (sin encajes ni swap).
**Perfil completo por año (2027, 2028, ...): sin fuente automática.** La Secretaría de Finanzas lo publica solo como gráfico en su presentación trimestral, sin datos descargables. Alternativas: (1) cargar a mano la tabla anual de cada presentación trimestral en un archivo de configuración (unos 10 minutos por trimestre); (2) calcular el perfil de los bonos en dólares (Globales y Bonares) a partir de sus condiciones de emisión y del monto en circulación, que da el perfil con acreedores privados pero no el de organismos.

### Qué se actualiza solo y qué se carga a mano
| Dato | Fuente | Actualización |
|---|---|---|
| Núcleo, regulados, estacionales, bienes y servicios | CSV del INDEC | Automática |
| Desestacionalización y tasas 3m/3m | Cálculo propio (X-13) | Automática |
| Reservas netas, criterio FMI, futuros, vencimientos a 12 meses | Planilla NEDD del BCRA (PDF mensual) | Automática |
| Bandas cambiarias y compras del BCRA | Excel y API del BCRA | Automática |
| Indicador de consumo, medios de pago, supermercados online, patentamientos y consumo oficial | BCRA, INDEC y DNRPA | Automática |
| Ventas de Mercado Libre en Argentina | Sus resultados trimestrales | Manual (`MELI_GMV` en `scripts/consumo.py`, un número por trimestre) |
| Metas del FMI, resultados oficiales y desembolsos | Informes del FMI | Manual (`scripts/programa.py`) |
| Perfil de vencimientos por año | Secretaría de Finanzas (solo gráfico) | No incluido (ver alternativas) |

## 3. Cómo se leen juntas (las relaciones clave)

1. **Dólar → precios (pass-through):** saltos del oficial se trasladan a la inflación en 1 a 3 meses.
2. **Tasa real → brecha y dólar:** tasas reales negativas suelen ampliar la brecha; positivas la comprimen.
3. **Fiscal → monetario → inflación:** déficit financiado con emisión expande la base y presiona precios.
4. **Saldo comercial + deuda → reservas → riesgo país:** más dólares en el BCRA bajan la percepción de riesgo.
5. **Salario real ↔ actividad:** el consumo es dos tercios del PBI; salario real y EMAE suelen moverse juntos.

## 4. Notas para modelos econométricos

- **Frecuencias:** `mensual.csv` ya trae todo a frecuencia mensual (diarias promediadas; reservas a fin de mes). Para trimestrales, agregá con promedio o último valor según sea flujo o stock.
- **Series en pesos:** no son estacionarias. Trabajá en logaritmos y diferencias (`Δlog`), o usá las versiones reales e interanuales ya calculadas.
- **Estacionalidad:** las series “originales” (EMAE original, comercio, fiscal, recaudación) tienen estacionalidad marcada: usá dummies mensuales, las versiones “s.e.” ya calculadas con X-13 o variaciones interanuales. Ojo: si desestacionalizás y después estimás con dummies, estás sacando la estacionalidad dos veces.
- **Quiebres estructurales:** IPC con apagón 2007-2015 (el INDEC reconstruyó la serie nacional desde dic-2016); cepo 2011-2015 y 2019-2025; cambio de régimen cambiario en 2025; pagos con débito desde agosto de 2026 (ver Consumo). Considerá dummies o submuestras.
- **Brechas:** existen solo bajo controles cambiarios; fuera de ellos son ruido cercano a cero.
- **Revisión de datos:** INDEC revisa EMAE y comercio. Si corrés modelos en tiempo real, guardá una copia del CSV con la fecha (el historial del repo también guarda cada versión).
