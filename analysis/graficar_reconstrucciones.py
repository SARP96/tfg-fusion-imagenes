#!/usr/bin/env python3
"""Lámina de imágenes CT, MRI y fusiones reconstruidas de los pares seleccionados.

Requiere haber ejecutado ReconstructionRunner (Java). Todas las imágenes se
muestran en 8 bits con la misma escala de gris fija [0, 255], sin realce ni
reescalado de contraste, para que las condiciones de visualización sean
equivalentes entre fuentes y fusiones.

También crea, si no existe, una ficha vacía para la inspección visual.

Uso:
    python analysis/graficar_reconstrucciones.py \
        --rec analysis/salida/reconstrucciones --out analysis/salida/figuras
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.image import imread  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analizar_indicadores import TEXTO, TEXTO_2, estilo, guardar  # noqa: E402

ORDEN = ["extremo_entropia", "bellman_zadeh", "extremo_ssim"]
TITULO = {"extremo_entropia": "Extremo de entropía",
          "bellman_zadeh": "Compromiso Bellman-Zadeh",
          "extremo_ssim": "Extremo de SSIM"}


def leer_gris(ruta: Path):
    img = imread(ruta)
    if img.ndim == 3:
        img = img[..., 0]
    # matplotlib devuelve PNG de 8 bits en [0, 1]; se vuelve a [0, 255].
    return img * 255.0 if img.max() <= 1.0 else img


def mostrar(eje, img):
    eje.imshow(img, cmap="gray", vmin=0, vmax=255, interpolation="nearest")
    eje.set_xticks([])
    eje.set_yticks([])
    for s in eje.spines.values():
        s.set_visible(False)
    eje.grid(False)


def lamina(rec: pd.DataFrame, carpeta: Path, config: str, out: Path, nombre: str):
    sub = rec[rec.config_id == config]
    pares = list(dict.fromkeys(sub.pair_id))
    fig, ejes = plt.subplots(len(pares), 5, figsize=(7.2, 2.35 * len(pares) + 0.3),
                             constrained_layout=True)
    for fila, par in zip(ejes, pares):
        s = sub[sub.pair_id == par].set_index("criterio")
        run, seed = int(s.run.iloc[0]), int(s.seed.iloc[0])
        mostrar(fila[0], leer_gris(carpeta / f"{par}_ct.png"))
        fila[0].set_title("CT", fontsize=8)
        fila[0].set_ylabel(f"{par}\n{config.replace('_', ' ')}, run {run}\n"
                           f"semilla {seed}", fontsize=6.5, color=TEXTO)
        mostrar(fila[1], leer_gris(carpeta / f"{par}_mri.png"))
        fila[1].set_title("MRI", fontsize=8)
        for eje, crit in zip(fila[2:], ORDEN):
            f = s.loc[crit]
            mostrar(eje, leer_gris(carpeta / f.imagen_png))
            eje.set_title(TITULO[crit], fontsize=7.5)
            eje.set_xlabel(
                f"r = {int(f.r)}, mWTH = {f.m_wth:.4f}\nmBTH = {f.m_bth:.4f}\n"
                f"H/8 = {f.entropy_reconstruida:.4f}\nSSIM = {f.ssim_reconstruido:.4f}",
                fontsize=6, color=TEXTO_2, linespacing=1.2)
    guardar(fig, out, nombre)


def ficha(rec: pd.DataFrame, ruta: Path):
    if ruta.exists():
        print(f"La ficha {ruta} ya existe; no se sobrescribe.")
        return
    f = rec[["pair_id", "config_id", "run", "seed", "criterio", "r", "m_wth",
             "m_bth", "imagen_png"]].copy()
    for col in ["detalle_ct_preservado", "detalle_mri_preservado", "halos",
                "ruido", "saturacion", "perdida_estructuras", "observaciones",
                "evaluador", "fecha"]:
        f[col] = ""
    f.to_csv(ruta, index=False)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rec", type=Path,
                    default=Path("analysis/salida/reconstrucciones"))
    ap.add_argument("--out", type=Path, default=Path("analysis/salida/figuras"))
    args = ap.parse_args()
    rec = pd.read_csv(args.rec / "reconstrucciones.csv")
    if not rec.dentro_tolerancia.all():
        sys.exit("ERROR: hay reconstrucciones fuera de tolerancia; revisar antes de graficar.")
    estilo()
    plt.rcParams["axes.grid"] = False
    lamina(rec, args.rec, "P40_G150", args.out, "fig_fusiones_p40g150")
    lamina(rec, args.rec, "P30_G30", args.out, "fig_fusiones_p30g30")
    ficha(rec, args.rec / "ficha_inspeccion_visual.csv")
    print(f"Figuras en {args.out}")


if __name__ == "__main__":
    main()
