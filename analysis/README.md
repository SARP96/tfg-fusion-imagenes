# Análisis cuantitativo de la corrida formal

Este directorio procesa los resultados ya guardados de la corrida formal
`results/runs/20261012-091255/` (commit `b79440d`). **No ejecuta SMPSO**, no
modifica el código Java y no modifica los CSV formales: solo los lee.

## Cómo regenerar las salidas

Desde la raíz del repositorio:

```bash
python3 -m venv .venv-analisis
.venv-analisis/bin/pip install -r analysis/requirements.txt
.venv-analisis/bin/python analysis/analizar_indicadores.py \
    --run-dir results/runs/20261012-091255 --out analysis/salida
```

Para la selección visual (protocolo en `docs/protocolo-seleccion-visual.md`)
y las figuras de frentes, después del paso anterior:

```bash
.venv-analisis/bin/python analysis/seleccionar_soluciones.py
.venv-analisis/bin/python analysis/graficar_frentes.py
./scripts/reconstruir-seleccion.sh          # Java: reconstruye y verifica
.venv-analisis/bin/python analysis/graficar_reconstrucciones.py
```

`reconstruir-seleccion.sh` usa `ReconstructionRunner`, que reutiliza
`FusionCache.evaluate` y `fuse` del plugin (misma carga, misma conversión a
8 bits, mismos límites leídos de `metadata.txt`). Recalcula entropía y SSIM y
termina con error si alguna diferencia con el CSV supera `1e-6`.

Los scripts comprueban antes que `metrics.csv` y `runs.csv` coincidan con
`output-sha256.txt`; si no coinciden, se detienen. Cada uno tarda menos de 20 segundos.

## Procedimiento

1. **Réplicas → resumen por par y configuración.** Las 30 réplicas de cada
   celda par × configuración se resumen con mediana, Q1, Q3, RIQ, media y
   desviación estándar de HV, IGD, tiempo (`duration_ms`) y tamaño de frente.
2. **Un valor por bloque.** Para comparar configuraciones se usa la mediana de
   las 30 réplicas de cada par. Los 184 pares son los bloques; las réplicas no
   se cuentan como pares.
3. **Friedman** separado para HV, IGD y tiempo (n = 184, k = 25), con la W de
   Kendall como tamaño del efecto global.
4. **Post-hoc:** Wilcoxon de rangos con signo, pareado por par, para las 300
   comparaciones de cada indicador (`zero_method="pratt"`), con corrección de
   Holm dentro de cada indicador. Magnitud: correlación biserial de rangos
   pareada (r; umbrales orientativos 0.1/0.3/0.5) y mediana de las diferencias.
5. **Calidad frente a costo:** se marcan las configuraciones no dominadas
   (menor costo, mayor HV mediano). El costo se mide de dos formas:
   evaluaciones (determinista: partículas × (generaciones + 1)) y tiempo.

## Salidas (`analysis/salida/`, no versionadas)

| Archivo | Contenido |
| --- | --- |
| `tablas/resumen_par_configuracion.csv` | 4.600 filas: resumen de las 30 réplicas por par y configuración. |
| `tablas/resumen_configuraciones.csv` | 25 filas: mediana y cuartiles entre pares, RIQ típico entre réplicas, rango medio de Friedman y marca de no dominada. |
| `tablas/friedman.csv`, `tablas/tabla_friedman.tex` | Prueba de Friedman y W de Kendall por indicador. |
| `tablas/posthoc_{hv,igd,tiempo}.csv` | 300 comparaciones por indicador con p, p de Holm, r y dirección. |
| `tablas/tabla_resumen_configuraciones.tex` | Tabla para el libro: mediana [Q1; Q3] y rango medio por configuración. |
| `figuras/*.pdf` / `*.png` | Mapas de calor, convergencia por generaciones, calidad vs. costo y matrices post-hoc. |
| `seleccion/pares_sorteados.csv` | Los 3 `pair_id` sorteados con la semilla 20261213. |
| `seleccion/corridas_representativas.csv` | Corrida 15.ª por HV de cada par en P40 G150 y P30 G30, con su semilla SMPSO. |
| `seleccion/frentes_corridas_seleccionadas.csv` | Frentes individuales de esas corridas, extraídos de `fronts.csv`. |
| `seleccion/soluciones_seleccionadas.csv` | Extremo de entropía, extremo de SSIM y compromiso Bellman-Zadeh por corrida, con z y coincidencias. |
| `figuras/fig_frentes_*.pdf` | Frentes de los pares seleccionados: P*, consolidado, corrida representativa y soluciones elegidas. |
| `reconstrucciones/reconstrucciones.csv` | Por solución: objetivos del CSV, objetivos recalculados, diferencias, archivos y SHA-256 del PNG. |
| `reconstrucciones/*.png`, `*.tif` | Fusiones en 8 bits (PNG, mismo redondeo que la entropía) y en float (TIFF), más CT y MRI de 8 bits usadas. |
| `reconstrucciones/ficha_inspeccion_visual.csv` | Ficha vacía para registrar detalles preservados, halos, ruido, saturación y pérdida de estructuras. No se sobrescribe. |
| `figuras/fig_fusiones_{p40g150,p30g30}.pdf` | Láminas CT, MRI y las tres fusiones por par, escala de gris fija [0, 255]. |
| `manifiesto.json` | Hashes de entrada, versiones de bibliotecas y comando usado. |

Las tablas `.tex` son fragmentos `tabular` (sin `table`, sin leyenda) para
incluir con `\input{}` desde el capítulo correspondiente; las figuras se copian
a `imagenes/` de la plantilla al momento de redactar.

## Cautelas de interpretación

- HV e IGD están normalizados con el ideal y nadir empíricos **de cada par**.
  Sirven para comparar configuraciones dentro de este diseño; no permiten
  calificar a un par como «fácil» o «difícil» ni comparar con valores
  publicados por otros autores.
- `P*` es la unión no dominada de todas las corridas: es una referencia
  empírica, no el frente verdadero.
- Con 184 bloques casi cualquier diferencia resulta significativa; por eso se
  informan siempre r y la mediana de las diferencias. En la meseta de HV hay
  diferencias significativas del orden de 10⁻⁴ que no tienen relevancia
  práctica.
- `duration_ms` es tiempo de pared por corrida con 8 hilos concurrentes en un
  Apple M4 y no incluye el precálculo de mapas morfológicos (compartido por
  par). Es comparable entre configuraciones de esta corrida, no un tiempo
  absoluto de referencia. Las evaluaciones son la medida de costo exacta.
