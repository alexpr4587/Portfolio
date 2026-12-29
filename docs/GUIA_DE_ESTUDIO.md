# Guía de Estudio del Proyecto

Esta guía es para estudiar el repositorio y poder explicarlo con honestidad en
una entrevista técnica o de producto. No es una guía de inversión ni una promesa
de rendimientos. El proyecto es un **prototipo de investigación y aprendizaje**:
parte del stack está construido y probado, parte es parcial y parte es una
propuesta documentada.

## 1. Qué es el proyecto en una frase

Portfolio OS reúne tres sistemas separados:

1. **Aplicación web** (`backend/app/`, `frontend/`): FastAPI + SQLite + JS sin
   framework. Sincroniza IBKR en solo lectura o importa extracts de IBKR, guarda
   el libro de registro y calcula vistas de cartera, riesgo, fundamentales,
   construcción y diagnóstico.
2. **Biblioteca de investigación** (`src/`): estimadores, optimizadores, motor de
   cartera y modelos avanzados reutilizables por los notebooks.
3. **Laboratorios de investigación** (`research/notebooks/Phases/`): seis fases
   reproducibles sobre un snapshot congelado que producen resultados JSON,
   companions y model cards. No están conectados al dashboard.

La app **no importa** `src/`; Docker solo copia `backend/` y `frontend/`. Esta
separación es deliberada y aparece en `ARCHITECTURE.md`.

## 2. Orden de lectura recomendado

1. `README.md`: qué es, qué funciona, demo sin IBKR, reproducción y limitaciones.
2. `ARCHITECTURE.md`: los tres sistemas, flujos de datos y mapa de directorios.
3. `docs/METHODS.md`: fórmula, supuestos, interpretación, limitaciones, fuente y
   test de cada método.
4. `docs/DATA_DICTIONARY.md`: tablas SQLite, snapshot, configs y resultados.
5. `docs/PROJECT_STATUS.md`: estado generado de cada feature
   (`built`/`partial`/`planned`). Es la referencia de alcance; no el marketing.
6. `docs/ASSUMPTIONS.md` y `docs/LIMITATIONS.md`: parámetros y advertencias.
7. `docs/DEVELOPMENT.md`: entorno, demo, tests, generadores y contribución.
8. Companions de fase en `research/notebooks/Phases/*_lab.md`, en orden 1 → 6.
9. `research/models/`: model cards de las fases con modelo.
10. `docs/history/`: auditoría y planes históricos; solo como contexto, no como
    estado actual.

## 3. Mapa conceptual de las seis fases

| Fase | Pregunta que responde | Idea central |
|---|---|---|
| 1 | ¿Cómo va la cartera y de dónde vienen los flujos? | TWR, MWR/XIRR, benchmark, atribución, drawdowns |
| 2 | ¿En qué se parece la cartera al mercado y a factores? | Exposiciones, concentración, covarianza, factores proxy, solapamiento con ETFs |
| 3 | ¿Cuánto puede perder y cómo de gruesa es la cola? | Volatilidad, VaR/ES por varios métodos, backtests, estrés, liquidez |
| 4 | ¿Qué dicen los fundamentales y qué crecimiento implica el precio? | ROIC, FCF, valoración, DCF inverso, plantillas de bancos |
| 5 | ¿Cómo construir una cartera y validarla fuera de muestra? | Min varianza, HRP, Black–Litterman, CVaR, costos, backtest OOS |
| 6 | ¿Los modelos avanzados mejoran de forma robusta? | PCA, factores, HMM, Bayes jerárquico, GARCH/DCC, forecast, scorecard |

## 4. Ejemplos calculados a mano por concepto

Los ejemplos usan números redondos para mostrar la mecánica; cuando se cita un
resultado del repositorio, sale de `research/results/*.json`. En una entrevista,
explica primero la fórmula y después qué mide de verdad.

### 4.1 TWR vs MWR y flujos externos

Empieza con `100` de capital. Al final del primer subperíodo vale `110`. Justo
entonces depositas `10` (ahora hay `120`) y al final del segundo subperíodo vale
`114`.

- Retorno subperíodo 1: `110 / 100 - 1 = 10%`.
- Retorno subperíodo 2: `114 / 120 - 1 = -5%`.
- **TWR** encadena subperíodos: `1.10 × 0.95 - 1 = 4.5%`.
- **MWR/XIRR** resuelve el valor del dinero en el tiempo:
  `100(1+r)^2 + 10(1+r) = 114`, que da aproximadamente `1.9%`.

Interpretación: el gestor perdió `5%` en el segundo tramo, pero el inversor puso
dinero justo antes de esa pérdida; por eso su experiencia (MWR) es peor que el
retorno de la estrategia (TWR). En el libro canónico de Phase 1, el TWR
acumulado es `790.67%`, el anualizado `31.67%`, el MWR `31.60%` y los flujos
netos `7000`, con capital inicial `100000`.

### 4.2 Pesos, retorno ponderado y drift

Cartera de dos activos con pesos `60%` y `40%`. El activo A sube `20%` y el B
cae `10%`.

- Valor final: `60 × 1.20 = 72` y `40 × 0.90 = 36`; total `108` sobre `100`.
- Retorno de cartera: `8%` (también `60% × 20% + 40% × (-10%) = 8%`).
- Pesos nuevos: `72 / 108 = 67%` y `36 / 108 = 33%`.

Los pesos se mueven solos si no rebalanceas. Por eso Phase 1 muestra el libro
buy-and-hold con NVDA en `54.96%` frente al `12%` objetivo; el
`rebalanced_monthly` y `rebalanced_daily` controlan ese drift a cambio de
turnover.

### 4.3 Anualización y Sharpe

Con volatilidad diaria `1%` y `252` días de trading, la aproximación anual es
`1% × √252 ≈ 16%`. El Sharpe se define como retorno anual en exceso dividido por
volatilidad anual. Si el exceso esperado es `8%` y la volatilidad `16%`, el
Sharpe es `0.5`.

La convención del proyecto es Sharpe aritmético con exceso diario y tasa libre
de riesgo histórica: `^IRX`, con `^TNX` de respaldo y un clamp de `0%` a `8%`.
La tasa más reciente del snapshot es `4.29%`. El libro Phase 1 tiene retorno
anual `31.67%`, volatilidad `29.78%` y Sharpe `0.98`; el Sharpe del dashboard
`sharpe_rf0` se muestra aparte porque usa tasa cero y no es comparable sin leer
la etiqueta.

### 4.4 Covarianza, correlación y diversificación

Dos activos con volatilidad `20%` cada uno, pesos `50%` y correlación `0.5`:

- Varianza de cartera:
  `0.25 × 0.20² + 0.25 × 0.20² + 2 × 0.25 × 0.5 × 0.20² = 0.03`.
- Volatilidad: `√0.03 ≈ 17.3%`, menor que `20%` por diversificación.

Con correlación `1` no hay reducción; con correlación negativa la reducción es
mayor. Phase 2 compara covarianza muestral, Ledoit–Wolf, OAS y la implícita en
factores; el conditioning number y el shrinkage importan cuando hay muchos
activos y pocos datos. Phase 3 muestra para la cartera de investigación una
volatilidad muestral de `20.73%`, EWMA `25.02%` y realizada a 21 días `28.18%`:
la volatilidad cambia con el régimen.

### 4.5 VaR, ES y por qué Cornish–Fisher puede rechazarse

VaR al `99%` es el umbral de pérdida que se supera el `1%` de los días; ES (o
CVaR) es el promedio de las pérdidas *más allá* de ese umbral. Para una normal
con volatilidad diaria `1%`, `z = 2.33` da un VaR aproximado de `2.3%`.

El proyecto reporta para el libro de investigación: VaR histórico 1 día al `99%`
de `3.59%`, ES `5.13%`, VaR normal paramétrico `2.95%` y ES `3.40%`. El método
Cornish–Fisher intenta corregir por asimetría y curtosis, pero se invalida
cuando `|z_CF| > 4.0`; en este libro `z_CF = -4.96` y exceso de curtosis
`11.52`, así que se rechaza en vez de publicar un número engañoso. En una
entrevista aclara: el VaR es condicional al método, la ventana y el libro
constante; no es una garantía de pérdida máxima.

### 4.6 Regresión de factores y atribución

El modelo de atribución de Phase 1 es una regresión diaria de exceso de retorno
sobre proxies de factores: `exceso = alpha + Σ beta_k × factor_k + residual`.
Los resultados anualizados: exceso de cartera `29.23%`, contribución total de
factores `20.36%`, alpha `8.87%`, `R² = 0.84` y residual anualizado
prácticamente `0`. La suma reconcilia: `20.36% + 8.87% ≈ 29.23%`.

Advertencia: los factores son proxies de ETFs (`SPY`, `IWM`, `IWD`, `IWF`,
`QUAL`, `USMV`), no los factores oficiales de Fama–French. Es una foto
descriptiva in-sample; no prueba alpha persistente. Phase 2 añade Brinson–Fachler
y Carino para separar asignación, selección e interacción.

### 4.7 Fundamentales: ROIC, FCF y DCF inverso

Para una empresa estándar, el valor de empresa `EV = market cap + deuda - caja`
y `EV/EBITDA` compara el precio con el flujo operativo antes de intereses,
impuestos y amortizaciones. El ROIC compara el beneficio operativo después de
impuestos con el capital invertido.

Ejemplo numérico de AAPL en el snapshot: ROIC `68.26%`, FCF `136.06` mil
millones, margen FCF `28.41%` y conversión FCF `1.03`. El DCF inverso pregunta
qué crecimiento debe crecer el FCF para justificar el precio actual; con costo
de capital alrededor de `10%`, el mercado implicaba crecimiento a 5 años de
`28.31%` y a 10 años de `16.37%`. No es un precio objetivo: es una expectativa
implícita bajo supuestos.

JPM se evalúa con plantilla de banco: ROIC, FCF, deuda neta/EBITDA, cobertura de
intereses y EV/EBITDA se marcan como `n/a` porque no son métricas comparables
para un banco; no se rellenan con ceros. El audit de splits comprueba que
acciones y precios estén en la misma base.

### 4.8 Construcción de carteras y evaluación fuera de muestra

Con `8` activos, el peso equiponderado es `100% / 8 = 12.5%`. En Phase 5, el
modelo de referencia elegido es HRP con covarianza Ledoit–Wolf: pesos JNJ
`30.41%`, PG `29.85%`, XOM `9.39%`, HD `10.96%` y los demás menores. Su
volatilidad es `16.16%` frente a `19.75%` del equiponderado, pero su Sharpe es
`0.85` frente a `1.09`: se eligió por menor volatilidad, no por mayor Sharpe. En
una entrevista dilo explícitamente; confundir Sharpe in-sample con rentabilidad
futura es un error.

El backtest entrena con datos hasta `2021-12-31` y evalúa desde `2022-01-01`.
Compara rebalanceo mensual contra bandas de `5` puntos porcentuales y aplica
costos de transacción; el resultado de que las bandas reduzcan turnover y mejor
en esta muestra es específico de esta muestra, no una ley universal. La frontera
eficiente muestra puntos in-sample; los números realizados fuera de muestra son
la parte honesta.

### 4.9 Black–Litterman, CVaR y Kelly fraccional

Black–Litterman mezcla un prior de equilibrio (en el proyecto, pesos actuales o
capitalización) con vistas. Parámetros del config: aversión al riesgo `2.5`,
`tau = 0.05`, confianza de vista `0.35` y escala de tilt `0.01`. Si una vista es
poco creíble, el posterior queda cerca del prior; si sube la confianza, los
pesos se mueven más.

CVaR puede optimizarse con un programa lineal; la versión regularizada añade
límites de peso `2%`–`25%` y una penalización de diversificación. Kelly
fraccional escala la posición arriesgada: en Phase 5, Kelly al `50%` deja `35%`
en caja, con retorno esperado `22.85%` y volatilidad `18.36%`. Son estimaciones
bajo supuestos, no una recomendación.

### 4.10 Inferencia estadística y scorecard

Phase 6 compara cada experimento contra una línea base con una regla exigente:
mejora fuera de muestra, `p < 0.10` y ganar al menos `2/3` de los subperíodos.
Ejemplo: la estabilidad de cargas PCA tiene `p = 0.0708`, pero gana `0` de `3`
subperíodos, así que el veredicto es `failed`. Otro ejemplo: las medias
bayesianas jerárquicas tienen `p = 0.38` y ganan `2` de `3`, pero sin
significancia; el veredicto también falla. Esto muestra que un p-valor bajo no
basta si la mejora no es estable, y que ganar en varios subperíodos no basta si
puede ser azar.

El bootstrap de bloques remuestrea bloques de `20` días para preservar
autocorrelación; los p-valores del dashboard se ajustan por Holm cuando se hacen
comparaciones múltiples. Un resultado no significativo no demuestra ausencia de
ventaja; solo no da evidencia suficiente con estos datos.

### 4.11 Regímenes, Bayes jerárquico y modelos de volatilidad

Un HMM estima regímenes latentes (por ejemplo calma vs estrés) con `2`, `3` o
`4` estados y validación; en Phase 6 el filtrado es causal para evitar mirar el
futuro. La covarianza condicional al régimen se compara con la incondicional:
si pierde en el test, se reporta que pierde.

El modelo bayesiano jerárquico reduce las medias muestrales ruidosas de cada
activo hacia la media de su sector o la media global. La intensidad de
encogimiento depende de la varianza de la estimación y de la dispersión entre
grupos. En el snapshot, el `tau` positivo y la media global anual son `24.17%`;
en la práctica no mejora la predicción OOS de forma significativa (`p = 0.38`).
GARCH, EWMA y DCC modelan volatilidad/correlación condicional; se evalúan con
RMSE, R² fuera de muestra y comparaciones Diebold–Mariano, no por ajuste
in-sample.

## 5. Veinte preguntas de entrevista con respuestas honestas

1. **¿Qué es Portfolio OS?** Un prototipo personal de gestión e investigación
   de cartera: app web con libro de registro SQLite y sync IBKR solo lectura,
   más un stack de investigación offline con seis fases. No es un sistema de
   trading ni un track record en vivo.
2. **¿Por qué TWR y MWR?** TWR mide la estrategia eliminando el efecto de
   depósitos/retiros; MWR/XIRR mide la experiencia del inversor según el timing
   de sus flujos. Se reportan ambos y MWR solo se anualiza con ventanas de al
   menos `365` días y flujos.
3. **¿Dónde se calcula la tasa libre de riesgo?** Desde `^IRX` con respaldo
   `^TNX` en el snapshot, convertida a tasa diaria; clamp `0%`–`8%`; la última
   observación es `4.29%`. El dashboard también muestra `sharpe_rf0`, etiquetado
   como tasa cero.
4. **¿Por qué anualizar con 252 días y no 365?** Porque los retornos son de
   sesiones de mercado; `252` es la convención de días de trading. El riesgo de
   usar mal la convención es comparar Sharpe/volatilidades con bases distintas.
5. **¿Qué es covarianza shrinkage?** Una estimación de covarianza sesgada hacia
   una matriz objetivo (identidad escalada) para reducir ruido cuando hay muchos
   activos y pocos datos. Phase 2 compara muestral, Ledoit–Wolf, OAS y
   factor-implied, y monitorea conditioning number.
6. **¿VaR histórico vs paramétrico?** El histórico usa la distribución empírica
   y captura colas gruesas; el paramétrico normal es más suave y suele
   subestimar colas. En el libro, VaR 99% histórico `3.59%` vs normal `2.95%`.
7. **¿Qué es Expected Shortfall?** El promedio de pérdidas que superan el VaR;
   es coherente y más informativo que VaR en la cola. Reportado junto al VaR,
   por ejemplo ES histórico 99% `5.13%`.
8. **¿Por qué rechazaron Cornish–Fisher?** Porque el ajuste de asimetría y
   curtosis produjo `|z_CF| = 4.96`, por encima del umbral `4.0`, con exceso de
   curtosis `11.52`; publicar ese cuantil sería inestable.
9. **¿Cómo evitan look-ahead?** Snapshot congelado con fecha, ventanas
   train/test separadas (`2021-12-31` / `2022-01-01`), walk-forward con
   reentrenamiento y embargo en forecasting, filtrado causal en HMM y costos de
   transacción en backtest. Aun así, el snapshot es current-vintage.
10. **¿Cuál es el mayor problema de datos?** Que el snapshot de yfinance no es
    point-in-time: hay survivorship, restatements y metadatos actuales. Los
    resultados son diagnósticos, no una validación histórica perfecta.
11. **¿Qué son los proxies de factores?** ETFs como `SPY`, `IWM`, `IWD`, `IWF`,
    `QUAL`, `USMV` usados como aproximaciones de mercado, tamaño, valor,
    crecimiento, calidad y baja volatilidad. No son factores Fama–French
    oficiales.
12. **¿Cómo tratan los bancos en fundamentales?** Con plantilla de banco y
    máscara explícita de métricas no aplicables (ROIC, FCF, EV/EBITDA, etc.) en
    lugar de inventar valores; las métricas quedan `n/a` y se documentan.
13. **¿Qué es un DCF inverso?** Resolver el crecimiento implícito que el precio
    actual requiere dados los supuestos de descuento y flujo. Para AAPL, el
    modelo implica crecimiento a 5 años `28.31%` y a 10 años `16.37%`; es una
    expectativa del mercado, no un precio objetivo.
14. **¿Min varianza vs max Sharpe vs HRP?** Min varianza minimiza riesgo; max
    Sharpe usa retornos esperados y puede concentrarse; HRP usa clustering y
    bissección recursiva sin invertir la covarianza. En Phase 5 se eligió HRP
    por menor volatilidad que equiponderado, aunque su Sharpe fue menor.
15. **¿Qué hace Black–Litterman?** Combina un prior de equilibrio con vistas
    subjetivas o cuantitativas y produce un posterior; la confianza de la vista
    controla cuánto se aleja del prior. El proyecto reporta sensibilidad a
    `tau`, confianza y escala.
16. **¿Cómo prueban que una estrategia mejora de verdad?** Backtest fuera de
    muestra, costos, comparación con líneas base, Diebold–Mariano, bootstrap de
    bloques y una regla de scorecard que exige mejora, `p < 0.10` y `2/3` de
    subperíodos. En el repo muchos experimentos fallan esa regla y se reporta.
17. **¿Qué es el bootstrap de bloques?** Remuestrear bloques contiguos (aquí
    `20` días) para conservar autocorrelación y dependencia temporal; sirve para
    estimar incertidumbre de Sharpe/retornos sin asumir independencia diaria.
18. **¿Cómo funciona el HMM de regímenes?** Ajusta estados ocultos a retornos
    (probando `2`–`4` estados y varias semillas) y usa filtrado causal para que
    la probabilidad de régimen en t solo use información hasta t. Se evalúa si
    la covarianza condicional mejora OOS; si no, se reporta.
19. **¿Qué separa la app del stack de investigación?** La app usa `backend/app/`
    y SQLite para el libro real; el stack de investigación usa `src/` y
    notebooks sobre snapshot congelado. No comparten código de producción y
    Docker no incluye `src/`, lo que evita mezclar estados y dependencias.
20. **¿Cómo reproducir y qué no se puede reproducir?** `pytest`, `make check-ci`
    y `make smoke` corren sin snapshot; README y companions se regeneran con
    `docs/build_readme.py` y `docs/build_docs.py --check`. La reproducción
    completa de fases requiere el snapshot congelado gitignored y los libros
    derivados; en un clone limpio no se puede sin aportarlos.

## 6. Rutina de estudio sugerida

1. Ejecuta la demo sin IBKR y mira el flujo `import → snapshots → posiciones →
   performance`.
2. Lee Phase 1 y reproduce a mano el ejemplo de TWR/MWR y el drift.
3. Lee Methods de Phase 2–3 y explica en voz alta VaR vs ES y los supuestos de
   volatilidad.
4. Lee Phase 4 y discute por qué un banco no se valora igual que una empresa
   industrial.
5. Lee Phase 5 y distingue resultado in-sample vs backtest OOS con costos.
6. Lee el scorecard de Phase 6 y encuentra tres experimentos que fallaron y por
   qué.
7. Revisa `docs/LIMITATIONS.md` y `docs/PROJECT_STATUS.md` antes de cualquier
   entrevista: saber qué **no** está construido vale tanto como saber qué sí.

## 7. Errores comunes al explicar el proyecto

- Decir que el `31.67%` anual es tu rentabilidad: es el libro canónico de
  investigación; el libro real es otro y la muestra es corta y sesgada.
- Presentar el Sharpe de max-Sharpe in-sample como alcanzable OOS.
- Decir que el VaR es la pérdida máxima posible; no lo es.
- Confundir “built” con “production-grade”; el proyecto distingue ambos.
- Ocultar que el snapshot no es point-in-time o que la app no ejecuta órdenes.
- Presentar Phase 6 como validación de alpha; la mayoría de experimentos no
  supera la regla de robustez.
