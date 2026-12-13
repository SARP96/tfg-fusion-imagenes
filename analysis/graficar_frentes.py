#!/usr/bin/env python3
"""Figuras de frentes de Pareto de los pares seleccionados.

Requiere haber ejecutado antes analysis/seleccionar_soluciones.py. Dibuja, en el
espacio de objetivos (entropía normalizada, SSIM global promedio; ambos se
maximizan):

- el frente de referencia empírico P* del par (unión no dominada de todas las
  configuraciones y corridas),
- el frente consolidado de la configuración (30 corridas),
- el frente de la corrida representativa y las soluciones seleccionadas.

Uso:
    python analysis/graficar_frentes.py \
        --run-dir results/runs/20261012-091255 \
        --seleccion analysis/salida/seleccion --out analysis/salida/figuras
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analizar_indicadores import TEXTO, TEXTO_2, estilo, guardar  # noqa: E402

GRIS_REF = "#b5b5b5"
COLOR_CFG = {"P40_G150": "#257de0", "P30_G30": "#f47230"}
MARCADOR = {"extremo_entropia": ("^", "Extremo de entropía"),
            "extremo_ssim": ("s", "Extremo de SSIM"),
            "bellman_zadeh": ("*", "Compromiso Bellman-Zadeh")}
X, Y = "entropy_normalized", "ssim_global_average"


def leer_por_par(ruta: Path, pares: set[str]) -> pd.DataFrame:
    partes = [b[b.pair_id.isin(pares)]
              for b in pd.read_csv(ruta, chunksize=1_000_000)]
    return pd.concat(partes, ignore_index=True)


def dibujar_par(eje, par, cfgs, ref, cons, frentes, sel):
    r = ref[ref.pair_id == par].sort_values(X)
    eje.plot(r[X], r[Y], color=GRIS_REF, linewidth=2.2, zorder=1,
             label="$P^*$ (referencia empírica)")
    for cfg in cfgs:
        color = COLOR_CFG[cfg]
        nombre = cfg.replace("_", " ")
        c = cons[(cons.pair_id == par) & (cons.config_id == cfg)].sort_values(X)
        eje.plot(c[X], c[Y], color=color, linewidth=0.9, alpha=0.55, zorder=2,
                 label=f"Consolidado {nombre}")
        s = sel[(sel.pair_id == par) & (sel.config_id == cfg)]
        run = int(s.run.iloc[0])
        f = frentes[(frentes.pair_id == par) & (frentes.config_id == cfg)
                    & (frentes.run == run)].sort_values(X)
        eje.scatter(f[X], f[Y], s=12, color=color, edgecolors="white",
                    linewidths=0.6, zorder=3,
                    label=f"Corrida representativa {nombre}")
        for _, fila in s.iterrows():
            m, _ = MARCADOR[fila.criterio]
            eje.scatter(fila[X], fila[Y], marker=m,
                        s=90 if m == "*" else 42, facecolors="none",
                        edgecolors=TEXTO, linewidths=1.1, zorder=4)
    corridas = ", ".join(f"{c.replace('_', ' ')} run {int(sel[(sel.pair_id == par) & (sel.config_id == c)].run.iloc[0])}"
                         for c in cfgs)
    eje.set_title(f"{par}\n{corridas}", fontsize=8)
    eje.set_xlabel("Entropía normalizada ($H/8$)")
    eje.set_ylabel("SSIM global promedio")
    eje.ticklabel_format(useOffset=False)


def figura(pares, cfgs, ref, cons, frentes, sel, out, nombre):
    fig, ejes = plt.subplots(1, len(pares), figsize=(7.2, 2.9),
                             constrained_layout=True)
    for eje, par in zip(ejes, pares):
        dibujar_par(eje, par, cfgs, ref, cons, frentes, sel)
    manejadores, etiquetas = ejes[0].get_legend_handles_labels()
    for m, texto in MARCADOR.values():
        manejadores.append(plt.Line2D([], [], marker=m, linestyle="",
                                      markerfacecolor="none",
                                      markeredgecolor=TEXTO,
                                      markersize=8 if m == "*" else 6))
        etiquetas.append(texto)
    fig.legend(manejadores, etiquetas, loc="outside lower center", ncol=3,
               frameon=False, fontsize=7)
    guardar(fig, out, nombre)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", type=Path,
                    default=Path("results/runs/20261012-091255"))
    ap.add_argument("--seleccion", type=Path,
                    default=Path("analysis/salida/seleccion"))
    ap.add_argument("--out", type=Path, default=Path("analysis/salida/figuras"))
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    sel = pd.read_csv(args.seleccion / "soluciones_seleccionadas.csv")
    frentes = pd.read_csv(args.seleccion / "frentes_corridas_seleccionadas.csv")
    pares = list(pd.read_csv(args.seleccion / "pares_sorteados.csv").pair_id)
    ref = leer_por_par(args.run_dir / "reference_fronts.csv", set(pares))
    cons = leer_por_par(args.run_dir / "consolidated_fronts.csv", set(pares))

    estilo()
    figura(pares, ["P40_G150"], ref, cons, frentes, sel, args.out,
           "fig_frentes_pares_seleccionados")
    figura(pares, ["P40_G150", "P30_G30"], ref, cons, frentes, sel, args.out,
           "fig_frentes_comparacion_p40g150_p30g30")
    print(f"Figuras en {args.out}")


if __name__ == "__main__":
    main()
