#!/usr/bin/env bash
# Reconstruye las fusiones de analysis/salida/seleccion/soluciones_seleccionadas.csv
# con el núcleo Java de la fusión y verifica entropía/SSIM contra la corrida formal.
# No ejecuta SMPSO ni modifica results/runs/.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

RUN_DIR="${RUN_DIR:-results/runs/20261012-091255}"
IJ_JAR="${IJ_JAR:-$HOME/.m2/repository/net/imagej/ij/1.54p/ij-1.54p.jar}"
SELECTION="${SELECTION:-analysis/salida/seleccion/soluciones_seleccionadas.csv}"
OUT="${OUT:-analysis/salida/reconstrucciones}"
JAR="target/SMPSO_TopHat_Fusion.jar"

[[ -f "$SELECTION" ]] || { echo "Falta $SELECTION: ejecute antes analysis/seleccionar_soluciones.py" >&2; exit 1; }
# Compila y prueba siempre: un JAR previo podría no contener ReconstructionRunner
# o estar desactualizado respecto del código fuente.
mvn -q clean verify
# Sin tubería: con pipefail, grep -q podría provocar SIGPIPE en unzip.
unzip -t "$JAR" py/fpuna/fusion/plugin/ReconstructionRunner.class >/dev/null \
  || { echo "El JAR no contiene ReconstructionRunner." >&2; exit 1; }
[[ -f "$IJ_JAR" ]] || { echo "No se encontró $IJ_JAR (defina IJ_JAR)." >&2; exit 1; }

java -Djava.awt.headless=true -cp "$JAR:$IJ_JAR" py.fpuna.fusion.plugin.ReconstructionRunner \
  --selection "$SELECTION" \
  --manifest experiments/manifests/ct-mri-184-pairs.csv \
  --metadata "$RUN_DIR/metadata.txt" \
  --out "$OUT"
