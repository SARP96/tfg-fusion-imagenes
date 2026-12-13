#!/usr/bin/env python3
"""Selección de pares, corridas y soluciones para la evaluación visual.

Aplica sin cambios el protocolo de docs/protocolo-seleccion-visual.md sobre los
resultados de la corrida formal. Solo lee los CSV formales; no reconstruye ni
muestra imágenes.

Uso:
    python analysis/seleccionar_soluciones.py \
        --run-dir results/runs/20261012-091255 \
        --manifest experiments/manifests/ct-mri-184-pairs.csv \
        --out analysis/salida/seleccion
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analizar_indicadores import sha256, verificar_entradas  # noqa: E402

SEMILLA_SORTEO = 20261213
N_PARES = 3
POSICION_CORRIDA = 15  # 15.ª de 30 ordenadas por HV ascendente (mediana inferior)
CONFIGURACIONES = {"P40_G150": "principal",
                   "P30_G30": "comparacion_calidad_costo"}


def sortear_pares(manifest: Path) -> list[str]:
    ids = sorted(pd.read_csv(manifest)["pair_id"].unique())
    rng = np.random.Generator(np.random.PCG64(SEMILLA_SORTEO))
    return list(rng.choice(ids, size=N_PARES, replace=False))


def corrida_representativa(metricas: pd.DataFrame, par: str, cfg: str) -> pd.Series:
    sub = metricas[(metricas.pair_id == par) & (metricas.config_id == cfg)]
    if len(sub) != 30:
        sys.exit(f"ERROR: {par} {cfg} tiene {len(sub)} corridas, se esperaban 30.")
    orden = sub.sort_values(["hypervolume", "run"], kind="mergesort")
    return orden.iloc[POSICION_CORRIDA - 1]


def leer_frentes(fronts: Path, claves: set[tuple[str, str, int]]) -> pd.DataFrame:
    """Lee fronts.csv por bloques y conserva solo las corridas pedidas."""
    pares = {c[0] for c in claves}
    partes = []
    for bloque in pd.read_csv(fronts, chunksize=1_000_000):
        bloque = bloque[bloque.pair_id.isin(pares)]
        if len(bloque):
            k = list(zip(bloque.pair_id, bloque.config_id, bloque.run))
            partes.append(bloque[[x in claves for x in k]])
    return pd.concat(partes, ignore_index=True)


def elegir(frente: pd.DataFrame, norma: pd.Series) -> list[dict]:
    f = frente.copy()
    f["z_entropia"] = ((norma.ideal_entropy - f.entropy_normalized)
                       / (norma.ideal_entropy - norma.nadir_entropy))
    f["z_ssim"] = ((norma.ideal_ssim - f.ssim_global_average)
                   / (norma.ideal_ssim - norma.nadir_ssim))
    f["bz_max_z"] = f[["z_entropia", "z_ssim"]].max(axis=1)
    f["bz_suma_z"] = f.z_entropia + f.z_ssim
    params = ["r", "m_wth", "m_bth"]
    reglas = {
        "extremo_entropia": (["entropy_normalized", "ssim_global_average", *params],
                             [False, False, True, True, True]),
        "extremo_ssim": (["ssim_global_average", "entropy_normalized", *params],
                         [False, False, True, True, True]),
        "bellman_zadeh": (["bz_max_z", "bz_suma_z", *params],
                          [True, True, True, True, True]),
    }
    salida = []
    for criterio, (cols, asc) in reglas.items():
        fila = f.sort_values(cols, ascending=asc, kind="mergesort").iloc[0]
        salida.append({"criterio": criterio, **fila.to_dict()})
    return salida


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", type=Path,
                    default=Path("results/runs/20261012-091255"))
    ap.add_argument("--manifest", type=Path,
                    default=Path("experiments/manifests/ct-mri-184-pairs.csv"))
    ap.add_argument("--out", type=Path, default=Path("analysis/salida/seleccion"))
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    hashes = verificar_entradas(args.run_dir,
                                ["metrics.csv", "fronts.csv", "normalization.csv"])
    hashes["manifest"] = sha256(args.manifest)

    pares = sortear_pares(args.manifest)
    pd.DataFrame({"orden_sorteo": range(1, N_PARES + 1), "pair_id": pares,
                  "semilla_sorteo": SEMILLA_SORTEO}).to_csv(
        args.out / "pares_sorteados.csv", index=False)
    print("Pares sorteados:", ", ".join(pares))

    metricas = pd.read_csv(args.run_dir / "metrics.csv")
    norma = pd.read_csv(args.run_dir / "normalization.csv").set_index("pair_id")

    corridas = []
    for par in pares:
        for cfg, rol in CONFIGURACIONES.items():
            c = corrida_representativa(metricas, par, cfg)
            corridas.append({"pair_id": par, "config_id": cfg, "rol": rol,
                             "run": int(c.run), "seed": int(c.seed),
                             "hypervolume": c.hypervolume, "igd": c.igd,
                             "posicion_por_hv": POSICION_CORRIDA})
    corridas = pd.DataFrame(corridas)
    corridas.to_csv(args.out / "corridas_representativas.csv", index=False,
                    float_format="%.12g")

    claves = {(r.pair_id, r.config_id, r.run) for r in corridas.itertuples()}
    frentes = leer_frentes(args.run_dir / "fronts.csv", claves)
    frentes.to_csv(args.out / "frentes_corridas_seleccionadas.csv", index=False,
                   float_format="%.12g")

    filas = []
    for c in corridas.itertuples():
        fr = frentes[(frentes.pair_id == c.pair_id) & (frentes.config_id == c.config_id)
                     & (frentes.run == c.run)]
        if fr.empty:
            sys.exit(f"ERROR: sin frente para {c.pair_id} {c.config_id} run {c.run}.")
        elegidas = elegir(fr, norma.loc[c.pair_id])
        for e in elegidas:
            k = (e["r"], e["m_wth"], e["m_bth"])
            coinciden = [o["criterio"] for o in elegidas
                         if (o["r"], o["m_wth"], o["m_bth"]) == k and o is not e]
            filas.append({
                "pair_id": c.pair_id, "config_id": c.config_id, "rol": c.rol,
                "run": c.run, "seed": c.seed, "tam_frente": len(fr),
                "criterio": e["criterio"], "r": int(e["r"]),
                "m_wth": e["m_wth"], "m_bth": e["m_bth"],
                "entropy_normalized": e["entropy_normalized"],
                "ssim_global_average": e["ssim_global_average"],
                "z_entropia": e["z_entropia"], "z_ssim": e["z_ssim"],
                "bz_max_z": e["bz_max_z"],
                "coincide_con": ";".join(coinciden),
            })
    sel = pd.DataFrame(filas)
    sel.to_csv(args.out / "soluciones_seleccionadas.csv", index=False,
               float_format="%.12g")
    print(sel[["pair_id", "config_id", "run", "criterio", "r", "m_wth", "m_bth",
               "entropy_normalized", "ssim_global_average", "coincide_con"]]
          .to_string(index=False))

    (args.out / "manifiesto_seleccion.json").write_text(json.dumps({
        "generado_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "protocolo": "docs/protocolo-seleccion-visual.md",
        "semilla_sorteo": SEMILLA_SORTEO,
        "numpy": np.__version__, "pandas": pd.__version__,
        "entradas_sha256": hashes,
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
