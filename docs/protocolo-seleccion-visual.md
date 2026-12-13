# Protocolo de selección para la evaluación visual

Fijado y aprobado el 2026-12-13, **después** de la corrida formal
`results/runs/20261012-091255/` (commit `b79440d`) y **antes** de reconstruir o
inspeccionar cualquier imagen fusionada. No es un prerregistro previo al
experimento: es una regla fijada antes de la inspección visual para que la
elección de ejemplos no dependa de cómo se ven las fusiones.

La selección es posterior a SMPSO y no forma parte del experimento: no cambia
los frentes, HV, IGD ni los CSV formales.

## 1. Configuraciones

- **Principal: P40 G150** (6040 evaluaciones). Tiene el mejor HV mediano
  (1.13353) y el mejor IGD mediano (0.00729), calculados como mediana entre los
  184 pares de la mediana de 30 corridas por par.
- **Comparación calidad-costo: P30 G30** (930 evaluaciones). Es la
  configuración de menor presupuesto cuyo HV mediano global queda a menos de
  1 % del de P40 G150 (0.74 % menor). Ese umbral es global: en 57 de los 184
  pares su HV mediano queda más de 1 % por debajo del mejor HV del par, y su
  IGD mediano es peor (0.01120). Se presenta como **alternativa eficiente según
  HV**, no como la mejor configuración. Se usa en tablas y, si aporta algo
  visible, en una figura adicional.

## 2. Pares

- Sorteo aleatorio simple, sin reemplazo, de **3** `pair_id` entre los 184 del
  manifiesto `experiments/manifests/ct-mri-184-pairs.csv`, ordenados
  lexicográficamente antes del sorteo.
- Generador: `numpy.random.Generator(numpy.random.PCG64(20261213))`,
  método `choice(..., size=3, replace=False)`, con la versión de NumPy fijada
  en `analysis/requirements.txt`.
- **Semilla de sorteo: `20261213`.** Es independiente de las semillas de
  SMPSO guardadas en `seeds.csv` y no se reutiliza para nada más.
- No se estratifica por HV ni IGD: están normalizados por par y no miden
  dificultad del caso.
- Los `pair_id` sorteados se guardan en `analysis/salida/seleccion/pares_sorteados.csv`
  y se registran en la sección 6 de este documento antes de reconstruir sus
  fusiones.
- Tres pares son ejemplos ilustrativos; no representan toda la variabilidad
  anatómica del conjunto.

## 3. Corrida representativa (por par y configuración)

- Se ordenan las 30 corridas por `hypervolume` ascendente y, ante empate, por
  `run` ascendente.
- Se toma la **15.ª** (índice 14 en base 0). Con 30 valores es la mediana
  inferior; la mediana estadística está entre la 15.ª y la 16.ª. Se elige la
  15.ª para seleccionar una corrida real y no un valor interpolado.

## 4. Soluciones dentro de esa corrida

Del frente individual de la corrida seleccionada (`fronts.csv`, filtrado por
`pair_id`, `config_id` y `run`):

| Criterio | Regla | Desempate determinista |
| --- | --- | --- |
| Extremo de entropía | máximo `entropy_normalized` | mayor `ssim_global_average`; luego menor `r`, `m_wth`, `m_bth` |
| Extremo de SSIM | máximo `ssim_global_average` | mayor `entropy_normalized`; luego menor `r`, `m_wth`, `m_bth` |
| Compromiso Bellman-Zadeh | mínimo de `max(z_H, z_SSIM)` | menor `z_H + z_SSIM`; luego menor `r`, `m_wth`, `m_bth` |

con `z_j = (ideal_j - f_j) / (ideal_j - nadir_j)`, ideal y nadir del par
tomados de `normalization.csv` (unión de todas las corridas y configuraciones).
`z = 0` es el mejor valor observado, por lo que minimizar `max(z_H, z_SSIM)`
equivale a maximizar `min(μ_H, μ_SSIM)` con `μ = 1 - z`.

Bellman-Zadeh se usa **solo como criterio descriptivo de compromiso** para
elegir qué imagen mostrar: no es una función objetivo nueva, no se aplicó
durante la optimización y no demuestra calidad diagnóstica.

Dos criterios pueden seleccionar la misma solución (por ejemplo, en un frente
de pocos puntos). En ese caso se informa así y **no** se fuerza la elección de
tres imágenes distintas.

## 5. Trazabilidad

Cada figura de imagen fusionada registra: `pair_id`, configuración, `run`,
semilla SMPSO, `r`, `mWTH`, `mBTH`, entropía normalizada y SSIM global del CSV,
y los valores recalculados en la reconstrucción. Los pesos del CSV tienen nueve
decimales: se espera una reconstrucción prácticamente equivalente, no
idéntica bit a bit sin verificarla.

## 6. Registro de la selección

Se completa al ejecutar `analysis/seleccionar_soluciones.py`, antes de la
reconstrucción.

Ejecutado el 2026-12-13 con `analysis/seleccionar_soluciones.py` (semilla de sorteo `20261213`), antes de reconstruir ninguna fusión.

**Pares sorteados (en orden de sorteo):** `ct_21006`, `ct_37003`, `ct_16013`.

| pair_id | Configuración | Rol | run | Semilla SMPSO | HV | IGD |
|---|---|---|---|---|---|---|
| ct_21006 | P40 G150 | principal | 13 | `-4344040639152351504` | 1.209033 | 0.000257 |
| ct_21006 | P30 G30 | comparacion calidad costo | 7 | `-4921243762575053458` | 1.208646 | 0.000322 |
| ct_37003 | P40 G150 | principal | 4 | `-8096600161062527228` | 1.200898 | 0.001748 |
| ct_37003 | P30 G30 | comparacion calidad costo | 3 | `-7384763367605748316` | 1.199070 | 0.002453 |
| ct_16013 | P40 G150 | principal | 6 | `-2877246680893119959` | 1.070509 | 0.008254 |
| ct_16013 | P30 G30 | comparacion calidad costo | 19 | `6445679034349926815` | 1.031423 | 0.015483 |

| pair_id | Configuración | Criterio | r | mWTH | mBTH | H/8 | SSIM | max(z) |
|---|---|---|---|---|---|---|---|---|
| ct_21006 | P40 G150 | extremo entropia | 1 | 0.454474198 | 0.350047959 | 0.533166 | 0.706471 | 0.0500 |
| ct_21006 | P40 G150 | extremo ssim | 1 | 0.350000000 | 0.350000000 | 0.531572 | 0.709702 | 0.0190 |
| ct_21006 | P40 G150 | bellman zadeh | 1 | 0.363687673 | 0.350022159 | 0.532753 | 0.709327 | 0.0058 |
| ct_21006 | P30 G30 | extremo entropia | 1 | 0.454305049 | 0.355692219 | 0.533134 | 0.706434 | 0.0505 |
| ct_21006 | P30 G30 | extremo ssim | 1 | 0.350000000 | 0.350000000 | 0.531572 | 0.709702 | 0.0190 |
| ct_21006 | P30 G30 | bellman zadeh | 1 | 0.363648947 | 0.350113984 | 0.532748 | 0.709327 | 0.0058 |
| ct_37003 | P40 G150 | extremo entropia | 1 | 2.000000000 | 0.350008940 | 0.581881 | 0.655024 | 0.2408 |
| ct_37003 | P40 G150 | extremo ssim | 1 | 0.350000000 | 0.350000000 | 0.569507 | 0.671814 | 0.1338 |
| ct_37003 | P40 G150 | bellman zadeh | 1 | 0.951864712 | 0.350146505 | 0.577477 | 0.668197 | 0.0519 |
| ct_37003 | P30 G30 | extremo entropia | 1 | 1.977035320 | 0.350072958 | 0.581692 | 0.655407 | 0.2353 |
| ct_37003 | P30 G30 | extremo ssim | 1 | 0.350000000 | 0.350000000 | 0.569507 | 0.671814 | 0.1338 |
| ct_37003 | P30 G30 | bellman zadeh | 1 | 0.948337220 | 0.350312705 | 0.576942 | 0.668222 | 0.0538 |
| ct_16013 | P40 G150 | extremo entropia | 15 | 0.477236021 | 0.428352450 | 0.569179 | 0.791532 | 0.4616 |
| ct_16013 | P40 G150 | extremo ssim | 1 | 0.350000000 | 0.350000000 | 0.550142 | 0.822852 | 0.8818 |
| ct_16013 | P40 G150 | bellman zadeh | 12 | 0.354237576 | 0.350827050 | 0.565396 | 0.809114 | 0.2025 |
| ct_16013 | P30 G30 | extremo entropia | 15 | 0.399354954 | 0.350000000 | 0.567952 | 0.802007 | 0.3072 |
| ct_16013 | P30 G30 | extremo ssim | 1 | 0.350000000 | 0.350000000 | 0.550142 | 0.822852 | 0.8818 |
| ct_16013 | P30 G30 | bellman zadeh | 12 | 0.350000000 | 0.362117410 | 0.565021 | 0.809308 | 0.1996 |

En los tres pares los tres criterios seleccionaron soluciones distintas.

Observación registrada antes de la inspección visual: en `ct_21006` el frente abarca un rango muy estrecho (entropía 0.5316–0.5332, SSIM 0.7065–0.7097), por lo que sus tres imágenes podrían ser visualmente casi indistinguibles. No se cambia la selección por ese motivo.

## 7. Verificación de la reconstrucción

Ejecutado el 2026-12-13 con `scripts/reconstruir-seleccion.sh`
(`ReconstructionRunner`). Las 18 soluciones (3 pares × 2 configuraciones × 3
criterios) se reconstruyeron con el núcleo `FusionCache` y los límites de
`metadata.txt`. Diferencia máxima con los objetivos del CSV: entropía
normalizada 4.6e-13 y SSIM 4.8e-11, todas dentro de la tolerancia 1e-6. Esto
indica una reconstrucción prácticamente equivalente; no se afirma identidad
bit a bit con las imágenes evaluadas durante la corrida. Detalle en
`analysis/salida/reconstrucciones/reconstrucciones.csv`.
