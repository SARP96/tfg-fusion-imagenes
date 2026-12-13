#!/usr/bin/env python3
"""Análisis cuantitativo reproducible de la corrida formal SMPSO Top-Hat (CT-MRI).

Lee los CSV de una corrida formal (sin modificarlos) y genera, en una carpeta de
salida propia, tablas y figuras para comparar las 25 configuraciones
(partículas x generaciones) según hipervolumen (HV), IGD y tiempo.

Procedimiento estadístico:

1. Las 30 réplicas de cada par y configuración se resumen primero (mediana,
   cuartiles, rango intercuartílico, media y desviación estándar).
2. Para comparar configuraciones se usa un único valor por par y configuración
   (la mediana de sus 30 réplicas). Cada par CT-MRI es un bloque; las réplicas
   nunca se tratan como pares independientes.
3. Prueba de Friedman separada para HV, IGD y tiempo (184 bloques, 25
   tratamientos), con W de Kendall como magnitud del efecto global.
4. Post-hoc: Wilcoxon de rangos con signo pareado por par para las 300
   comparaciones de cada indicador, con corrección de Holm dentro de cada
   indicador. Magnitud: correlación biserial de rangos para datos pareados y
   mediana de las diferencias por par.

HV e IGD están normalizados con el ideal y nadir empíricos de cada par: sirven
para comparar configuraciones dentro del diseño, no para calificar la
dificultad de un par.

Uso:
    python analysis/analizar_indicadores.py \
        --run-dir results/runs/20261012-091255 --out analysis/salida
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import scipy  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from scipy import stats  # noqa: E402

PARTICULAS = [4, 10, 20, 30, 40]
GENERACIONES = [10, 30, 50, 100, 150]
N_REPLICAS = 30

# Indicador -> (columna, etiqueta, ¿mayor es mejor?, unidad)
INDICADORES = {
    "hv": ("hypervolume", "HV", True, ""),
    "igd": ("igd", "IGD", False, ""),
    "tiempo": ("duration_ms", "Tiempo por corrida", False, "ms"),
}

# Paleta (rampa azul secuencial y par divergente azul-rojo con gris neutro).
AZUL = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#257de0", "#2370cd",
        "#1b64be", "#1757ac", "#0f4a96", "#0e3d7e"]
AZUL_ORDINAL = ["#84b9f3", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
ROJO_DIV = "#c62f30"
GRIS_MEDIO = "#efefef"
TEXTO = "#191919"
TEXTO_2 = "#666666"
REJILLA = "#e3e3e3"


# --------------------------------------------------------------------------
# Entrada y verificación
# --------------------------------------------------------------------------

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def verificar_entradas(run_dir: Path, nombres: list[str]) -> dict[str, str]:
    """Comprueba los CSV contra output-sha256.txt de la corrida formal."""
    esperados = {}
    lista = run_dir / "output-sha256.txt"
    if lista.exists():
        for linea in lista.read_text(encoding="utf-8").splitlines():
            if linea.strip():
                digest, ruta = linea.split(maxsplit=1)
                esperados[Path(ruta).name] = digest
    hashes = {}
    for nombre in nombres:
        digest = sha256(run_dir / nombre)
        hashes[nombre] = digest
        if nombre in esperados and esperados[nombre] != digest:
            sys.exit(f"ERROR: {nombre} no coincide con output-sha256.txt; "
                     "los datos de la corrida formal cambiaron.")
        if nombre not in esperados:
            print(f"AVISO: {nombre} no figura en output-sha256.txt", file=sys.stderr)
    return hashes


def cargar(run_dir: Path) -> pd.DataFrame:
    metricas = pd.read_csv(run_dir / "metrics.csv")
    corridas = pd.read_csv(
        run_dir / "runs.csv",
        usecols=["pair_id", "config_id", "run", "seed", "status",
                 "evaluations", "duration_ms", "front_size"])
    df = metricas.merge(corridas, on=["pair_id", "config_id", "run", "seed"],
                        how="inner", validate="one_to_one")
    if len(df) != len(metricas) or len(df) != len(corridas):
        sys.exit("ERROR: metrics.csv y runs.csv no se corresponden fila a fila.")
    if (df["status"] != "OK").any():
        sys.exit("ERROR: hay corridas con estado distinto de OK.")
    conteo = df.groupby(["pair_id", "config_id"]).size()
    if conteo.nunique() != 1 or conteo.iloc[0] != N_REPLICAS:
        sys.exit("ERROR: no todas las celdas par x configuración tienen "
                 f"{N_REPLICAS} réplicas.")
    return df


def config_id(p: int, g: int) -> str:
    return f"P{p}_G{g}"


ORDEN_CONFIG = [config_id(p, g) for p in PARTICULAS for g in GENERACIONES]


# --------------------------------------------------------------------------
# Resúmenes
# --------------------------------------------------------------------------

def q1(x):
    return x.quantile(0.25)


def q3(x):
    return x.quantile(0.75)


def resumir_replicas(df: pd.DataFrame) -> pd.DataFrame:
    """Un renglón por par x configuración con el resumen de sus 30 réplicas."""
    columnas = {"hypervolume": "hv", "igd": "igd", "duration_ms": "tiempo_ms",
                "front_size": "tam_frente"}
    agg = {}
    for col, corto in columnas.items():
        for nombre, fn in [("mediana", "median"), ("q1", q1), ("q3", q3),
                           ("media", "mean"), ("de", "std")]:
            agg[f"{corto}_{nombre}"] = (col, fn)
    agg["evaluaciones"] = ("evaluations", "first")
    agg["n_replicas"] = ("run", "size")
    res = (df.groupby(["pair_id", "config_id", "particles", "generations"])
             .agg(**agg).reset_index())
    for corto in columnas.values():
        res[f"{corto}_riq"] = res[f"{corto}_q3"] - res[f"{corto}_q1"]
    return res


def matriz_bloques(res: pd.DataFrame, columna: str) -> pd.DataFrame:
    """Filas = pares (bloques), columnas = configuraciones; valor resumido."""
    m = res.pivot(index="pair_id", columns="config_id", values=columna)
    return m[ORDEN_CONFIG]


def rangos_medios(m: pd.DataFrame, mayor_mejor: bool) -> pd.Series:
    r = m.rank(axis=1, ascending=not mayor_mejor, method="average")
    return r.mean(axis=0)


def resumir_configuraciones(res: pd.DataFrame) -> pd.DataFrame:
    filas = []
    for (p, g), grupo in res.groupby(["particles", "generations"]):
        fila = {"config_id": config_id(p, g), "particulas": p,
                "generaciones": g, "evaluaciones": int(grupo["evaluaciones"].iloc[0]),
                "n_pares": len(grupo)}
        for corto in ["hv", "igd", "tiempo_ms"]:
            v = grupo[f"{corto}_mediana"]
            fila[f"{corto}_mediana"] = v.median()
            fila[f"{corto}_q1"] = v.quantile(0.25)
            fila[f"{corto}_q3"] = v.quantile(0.75)
            # Variabilidad típica entre réplicas dentro de un par.
            fila[f"{corto}_riq_replicas_mediana"] = grupo[f"{corto}_riq"].median()
        filas.append(fila)
    out = pd.DataFrame(filas).set_index("config_id").loc[ORDEN_CONFIG]
    for clave, (_, _, mayor_mejor, _) in INDICADORES.items():
        corto = "tiempo_ms" if clave == "tiempo" else clave
        out[f"{corto}_rango_medio"] = rangos_medios(
            matriz_bloques(res, f"{corto}_mediana"), mayor_mejor)
    return out.reset_index()


# --------------------------------------------------------------------------
# Pruebas
# --------------------------------------------------------------------------

def holm(p: np.ndarray) -> np.ndarray:
    p = np.asarray(p, dtype=float)
    orden = np.argsort(p)
    m = len(p)
    ajustado = np.empty(m)
    acumulado = 0.0
    for i, idx in enumerate(orden):
        acumulado = max(acumulado, (m - i) * p[idx])
        ajustado[idx] = min(1.0, acumulado)
    return ajustado


def biserial_pareada(d: np.ndarray) -> float:
    """Correlación biserial de rangos para Wilcoxon pareado (Kerby, 2014).

    r = (T+ - T-) / (T+ + T-), sobre diferencias no nulas. Positivo: la
    primera configuración tiene valores mayores.
    """
    d = d[d != 0]
    if len(d) == 0:
        return 0.0
    rangos = stats.rankdata(np.abs(d))
    t_pos = rangos[d > 0].sum()
    t_neg = rangos[d < 0].sum()
    return float((t_pos - t_neg) / (t_pos + t_neg))


def friedman(m: pd.DataFrame) -> dict:
    n, k = m.shape
    chi2, p = stats.friedmanchisquare(*[m[c].to_numpy() for c in m.columns])
    return {"n_bloques": n, "k_configuraciones": k, "chi2": chi2,
            "gl": k - 1, "p": p, "w_kendall": chi2 / (n * (k - 1))}


def posthoc(m: pd.DataFrame, mayor_mejor: bool) -> pd.DataFrame:
    filas = []
    for a, b in itertools.combinations(m.columns, 2):
        d = (m[a] - m[b]).to_numpy()
        if np.all(d == 0):
            stat, p = np.nan, 1.0
        else:
            res = stats.wilcoxon(m[a], m[b], zero_method="pratt",
                                 alternative="two-sided", method="auto")
            stat, p = res.statistic, res.pvalue
        r = biserial_pareada(d)
        mejor = a if (r > 0) == mayor_mejor else b
        filas.append({"config_a": a, "config_b": b,
                      "mediana_diferencia_a_menos_b": float(np.median(d)),
                      "wilcoxon_estadistico": stat, "p": p,
                      "r_biserial": r,
                      "magnitud": magnitud(abs(r)),
                      "favorece": mejor if r != 0 else "empate"})
    out = pd.DataFrame(filas)
    out["p_holm"] = holm(out["p"].to_numpy())
    out["significativo_0_05"] = out["p_holm"] < 0.05
    return out


def magnitud(r: float) -> str:
    # Umbrales orientativos habituales para |r| (0,1 / 0,3 / 0,5).
    if r < 0.1:
        return "despreciable"
    if r < 0.3:
        return "pequeña"
    if r < 0.5:
        return "moderada"
    return "grande"


# --------------------------------------------------------------------------
# Figuras
# --------------------------------------------------------------------------

def estilo():
    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": ["Times New Roman", "Times", "Nimbus Roman",
                       "TeX Gyre Termes", "DejaVu Serif"],
        "mathtext.fontset": "stix",
        "font.size": 9,
        "axes.titlesize": 9,
        "axes.labelsize": 9,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "legend.fontsize": 8,
        "axes.edgecolor": TEXTO_2,
        "axes.labelcolor": TEXTO,
        "xtick.color": TEXTO_2,
        "ytick.color": TEXTO_2,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": REJILLA,
        "grid.linewidth": 0.6,
        "pdf.fonttype": 42,
        "savefig.bbox": "tight",
    })


def guardar(fig, out: Path, nombre: str):
    fig.savefig(out / f"{nombre}.pdf")
    fig.savefig(out / f"{nombre}.png", dpi=200)
    plt.close(fig)


def fig_mapas_calor(cfg: pd.DataFrame, out: Path):
    seq = LinearSegmentedColormap.from_list("azul", AZUL)
    # Color = rango medio de Friedman (1 = mejor); texto = mediana entre pares.
    paneles = [("hv_mediana", "hv_rango_medio", "HV", "{:.3f}"),
               ("igd_mediana", "igd_rango_medio", "IGD", "{:.4f}"),
               ("tiempo_ms_mediana", "tiempo_ms_rango_medio",
                "Tiempo por corrida (ms)", "{:.0f}")]
    fig, ejes = plt.subplots(1, 3, figsize=(7.2, 2.6), constrained_layout=True)
    for eje, (col, col_rango, titulo, fmt) in zip(ejes, paneles):
        def tabla(c):
            return (cfg.pivot(index="particulas", columns="generaciones",
                              values=c).loc[PARTICULAS, GENERACIONES].to_numpy())
        valores, rangos = tabla(col), tabla(col_rango)
        k = len(ORDEN_CONFIG)
        # Oscuro = mejor rango medio (1); claro = peor (k).
        eje.imshow(rangos, cmap=seq.reversed(), vmin=1, vmax=k, aspect="auto")
        eje.set_xticks(range(len(GENERACIONES)), GENERACIONES)
        eje.set_yticks(range(len(PARTICULAS)), PARTICULAS)
        eje.set_xlabel("Generaciones")
        eje.set_ylabel("Partículas")
        eje.set_title(titulo)
        eje.grid(False)
        for s in eje.spines.values():
            s.set_visible(False)
        normal = 1 - (rangos - 1) / (k - 1)
        for i in range(valores.shape[0]):
            for j in range(valores.shape[1]):
                color = "white" if normal[i, j] > 0.55 else TEXTO
                eje.text(j, i, fmt.format(valores[i, j]), ha="center",
                         va="center", fontsize=6.5, color=color)
    fig.text(0.5, -0.04, "Número: mediana entre pares de la mediana de 30 "
             "réplicas. Color: rango medio de Friedman (más oscuro = mejor; "
             "1 a 25).", ha="center",
             fontsize=7.5, color=TEXTO_2)
    guardar(fig, out, "fig_mapas_calor_configuraciones")


def fig_lineas(res: pd.DataFrame, out: Path):
    paneles = [("hv_mediana", "HV", False), ("igd_mediana", "IGD", True)]
    fig, ejes = plt.subplots(1, 2, figsize=(7.2, 2.8), constrained_layout=True)
    for eje, (col, etiqueta, log) in zip(ejes, paneles):
        for color, p in zip(AZUL_ORDINAL, PARTICULAS):
            sub = res[res["particles"] == p].groupby("generations")[col]
            med = sub.median().loc[GENERACIONES]
            lo = sub.quantile(0.25).loc[GENERACIONES]
            hi = sub.quantile(0.75).loc[GENERACIONES]
            if p in (PARTICULAS[0], PARTICULAS[-1]):
                eje.fill_between(GENERACIONES, lo, hi, color=color, alpha=0.12,
                                 linewidth=0)
            eje.plot(GENERACIONES, med, color=color, linewidth=1.6,
                     marker="o", markersize=3.5, label=f"{p} partículas")
        eje.set_xlabel("Generaciones")
        eje.set_ylabel(f"{etiqueta} (mediana por par)")
        eje.set_xticks(GENERACIONES)
        if log:
            eje.set_yscale("log")
    ejes[0].legend(frameon=False, loc="lower right")
    fig.text(0.5, -0.05, "Línea: mediana entre los 184 pares de la mediana de "
             "30 réplicas; banda (solo 4 y 40 partículas): rango intercuartílico.",
             ha="center", fontsize=7.5, color=TEXTO_2)
    guardar(fig, out, "fig_convergencia_generaciones")


def frente_no_dominado(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Configuraciones no dominadas minimizando costo (x) y maximizando HV (y)."""
    nd = np.ones(len(x), dtype=bool)
    for i in range(len(x)):
        domina = (x <= x[i]) & (y >= y[i]) & ((x < x[i]) | (y > y[i]))
        nd[i] = not domina.any()
    return nd


def fig_calidad_costo(cfg: pd.DataFrame, out: Path):
    fig, ejes = plt.subplots(1, 2, figsize=(7.2, 3.0), constrained_layout=True)
    paneles = [("evaluaciones", "Evaluaciones por corrida"),
               ("tiempo_ms_mediana", "Tiempo por corrida (ms, mediana)")]
    for eje, (col, etiqueta) in zip(ejes, paneles):
        x = cfg[col].to_numpy(dtype=float)
        y = cfg["hv_mediana"].to_numpy()
        nd = frente_no_dominado(x, y)
        colores = [AZUL_ORDINAL[PARTICULAS.index(p)] for p in cfg["particulas"]]
        eje.scatter(x, y, c=colores, s=22, zorder=3, edgecolors="white",
                    linewidths=0.8)
        orden = np.argsort(x[nd])
        eje.plot(x[nd][orden], y[nd][orden], color=TEXTO_2, linewidth=0.8,
                 linestyle="--", zorder=2)
        clave = []
        for n, i in enumerate(np.flatnonzero(nd)[orden], start=1):
            arriba = n % 2 == 1
            eje.annotate(str(n), (x[i], y[i]), textcoords="offset points",
                         xytext=(0, 6 if arriba else -10), ha="center",
                         fontsize=6.5, color=TEXTO)
            clave.append(f"{n}: {cfg['config_id'].iloc[i].replace('_', ' ')}")
        eje.text(0.98, 0.03, "No dominadas\n" + "\n".join(clave),
                 transform=eje.transAxes, ha="right", va="bottom",
                 fontsize=6, color=TEXTO_2, linespacing=1.15)
        eje.set_xscale("log")
        eje.set_xlabel(etiqueta)
        eje.set_ylabel("HV (mediana entre pares)")
    manejadores = [plt.Line2D([], [], marker="o", linestyle="", color=c,
                              markersize=5, label=f"{p} partículas")
                   for c, p in zip(AZUL_ORDINAL, PARTICULAS)]
    manejadores.append(plt.Line2D([], [], color=TEXTO_2, linestyle="--",
                                  label="No dominadas (costo vs. HV)"))
    fig.legend(handles=manejadores, loc="outside upper center", ncol=6,
               frameon=False)
    fig.text(0.5, -0.04, "HV: mediana entre los 184 pares de la mediana de 30 "
             "réplicas. Numeradas: configuraciones no dominadas en costo y HV.",
             ha="center", fontsize=7.5, color=TEXTO_2)
    guardar(fig, out, "fig_calidad_vs_costo")


def fig_posthoc(ph: pd.DataFrame, clave: str, etiqueta: str, mayor_mejor: bool,
                out: Path):
    """Matriz de r biserial (fila vs. columna), orientada a 'fila mejor'."""
    k = len(ORDEN_CONFIG)
    idx = {c: i for i, c in enumerate(ORDEN_CONFIG)}
    mat = np.full((k, k), np.nan)
    sig = np.zeros((k, k), dtype=bool)
    for _, f in ph.iterrows():
        i, j = idx[f["config_a"]], idx[f["config_b"]]
        r = f["r_biserial"] if mayor_mejor else -f["r_biserial"]
        mat[i, j], mat[j, i] = r, -r
        sig[i, j] = sig[j, i] = f["significativo_0_05"]
    div = LinearSegmentedColormap.from_list(
        "div", [ROJO_DIV, "#f19a9a", GRIS_MEDIO, "#84b9f3", "#1757ac"])
    fig, eje = plt.subplots(figsize=(5.6, 5.0), constrained_layout=True)
    im = eje.imshow(mat, cmap=div, vmin=-1, vmax=1)
    for i in range(k):
        for j in range(k):
            if i != j and not sig[i, j]:
                eje.text(j, i, "×", ha="center", va="center", fontsize=6,
                         color=TEXTO)
    etiquetas = [c.replace("_", " ") for c in ORDEN_CONFIG]
    eje.set_xticks(range(k), etiquetas, rotation=90, fontsize=6)
    eje.set_yticks(range(k), etiquetas, fontsize=6)
    eje.grid(False)
    for s in eje.spines.values():
        s.set_visible(False)
    cb = fig.colorbar(im, ax=eje, shrink=0.75)
    cb.set_label(f"r biserial ({etiqueta}): azul = fila mejor que columna",
                 fontsize=7.5)
    eje.set_title(f"Post-hoc Wilcoxon-Holm, {etiqueta}; «×» = no significativo "
                  "(α = 0.05)", fontsize=8)
    guardar(fig, out, f"fig_posthoc_{clave}")


# --------------------------------------------------------------------------
# Tablas LaTeX
# --------------------------------------------------------------------------

def fmt_mediana_riq(med, lo, hi, dec):
    return f"{med:.{dec}f} [{lo:.{dec}f}; {hi:.{dec}f}]"


def fmt_p(p):
    return "$<0.001$" if p < 0.001 else f"{p:.3f}"


def tabla_configuraciones(cfg: pd.DataFrame, out: Path):
    lineas = [
        "% Generado por analysis/analizar_indicadores.py. No editar a mano.",
        "\\begin{tabular}{rrr|cc|cc|cc}",
        "\\hline",
        "P & G & Eval. & HV & $\\bar R$ & IGD & $\\bar R$ & Tiempo (ms) & $\\bar R$ \\\\",
        "\\hline",
    ]
    for _, f in cfg.iterrows():
        lineas.append(
            f"{f.particulas} & {f.generaciones} & {f.evaluaciones} & "
            f"{fmt_mediana_riq(f.hv_mediana, f.hv_q1, f.hv_q3, 3)} & {f.hv_rango_medio:.1f} & "
            f"{fmt_mediana_riq(f.igd_mediana, f.igd_q1, f.igd_q3, 4)} & {f.igd_rango_medio:.1f} & "
            f"{fmt_mediana_riq(f.tiempo_ms_mediana, f.tiempo_ms_q1, f.tiempo_ms_q3, 0)} & "
            f"{f.tiempo_ms_rango_medio:.1f} \\\\")
        if f.generaciones == GENERACIONES[-1] and f.particulas != PARTICULAS[-1]:
            lineas.append("\\hline")
    lineas += ["\\hline", "\\end{tabular}"]
    (out / "tabla_resumen_configuraciones.tex").write_text(
        "\n".join(lineas) + "\n", encoding="utf-8")


def tabla_friedman(fr: pd.DataFrame, out: Path):
    lineas = [
        "% Generado por analysis/analizar_indicadores.py. No editar a mano.",
        "\\begin{tabular}{lrrrrr}",
        "\\hline",
        "Indicador & $n$ & $k$ & $\\chi^2_F$ & $p$ & $W$ de Kendall \\\\",
        "\\hline",
    ]
    for _, f in fr.iterrows():
        lineas.append(f"{f.etiqueta} & {f.n_bloques} & {f.k_configuraciones} & "
                      f"{f.chi2:.1f} & {fmt_p(f.p)} & {f.w_kendall:.3f} \\\\")
    lineas += ["\\hline", "\\end{tabular}"]
    (out / "tabla_friedman.tex").write_text("\n".join(lineas) + "\n",
                                            encoding="utf-8")


# --------------------------------------------------------------------------
# Principal
# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", type=Path,
                    default=Path("results/runs/20261012-091255"))
    ap.add_argument("--out", type=Path, default=Path("analysis/salida"))
    args = ap.parse_args()

    run_dir, out = args.run_dir, args.out
    tablas, figuras = out / "tablas", out / "figuras"
    for d in (tablas, figuras):
        d.mkdir(parents=True, exist_ok=True)

    hashes = verificar_entradas(run_dir, ["metrics.csv", "runs.csv"])
    df = cargar(run_dir)
    print(f"Corridas leídas: {len(df)}; pares: {df.pair_id.nunique()}; "
          f"configuraciones: {df.config_id.nunique()}")

    res = resumir_replicas(df)
    res.to_csv(tablas / "resumen_par_configuracion.csv", index=False,
               float_format="%.10g")
    cfg = resumir_configuraciones(res)
    cfg["no_dominada_evaluaciones_hv"] = frente_no_dominado(
        cfg["evaluaciones"].to_numpy(float), cfg["hv_mediana"].to_numpy())
    cfg["no_dominada_tiempo_hv"] = frente_no_dominado(
        cfg["tiempo_ms_mediana"].to_numpy(), cfg["hv_mediana"].to_numpy())
    cfg.to_csv(tablas / "resumen_configuraciones.csv", index=False,
               float_format="%.10g")

    filas_fr = []
    for clave, (_, etiqueta, mayor_mejor, _) in INDICADORES.items():
        corto = "tiempo_ms" if clave == "tiempo" else clave
        m = matriz_bloques(res, f"{corto}_mediana")
        fr = friedman(m)
        fr.update({"indicador": clave, "etiqueta": etiqueta,
                   "valor_por_bloque": "mediana de 30 réplicas"})
        filas_fr.append(fr)
        ph = posthoc(m, mayor_mejor)
        ph.to_csv(tablas / f"posthoc_{clave}.csv", index=False,
                  float_format="%.10g")
        print(f"{etiqueta}: chi2={fr['chi2']:.1f}, p={fr['p']:.3g}, "
              f"W={fr['w_kendall']:.3f}; post-hoc significativos: "
              f"{int(ph.significativo_0_05.sum())}/{len(ph)}")
    fr_df = pd.DataFrame(filas_fr)[["indicador", "etiqueta", "valor_por_bloque",
                                    "n_bloques", "k_configuraciones", "chi2",
                                    "gl", "p", "w_kendall"]]
    fr_df.to_csv(tablas / "friedman.csv", index=False, float_format="%.10g")

    tabla_configuraciones(cfg, tablas)
    tabla_friedman(fr_df, tablas)

    estilo()
    fig_mapas_calor(cfg, figuras)
    fig_lineas(res, figuras)
    fig_calidad_costo(cfg, figuras)
    for clave, (_, etiqueta, mayor_mejor, _) in INDICADORES.items():
        ph = pd.read_csv(tablas / f"posthoc_{clave}.csv")
        fig_posthoc(ph, clave, etiqueta, mayor_mejor, figuras)

    manifiesto = {
        "generado_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "comando": " ".join([Path(sys.argv[0]).as_posix(), *sys.argv[1:]]),
        "run_dir": run_dir.as_posix(),
        "entradas_sha256": hashes,
        "python": platform.python_version(),
        "pandas": pd.__version__, "numpy": np.__version__,
        "scipy": scipy.__version__, "matplotlib": matplotlib.__version__,
        "valor_por_bloque": "mediana de las 30 réplicas de cada par y configuración",
        "posthoc": "Wilcoxon pareado (zero_method=pratt), corrección de Holm "
                   "por indicador, r biserial de rangos pareada",
    }
    (out / "manifiesto.json").write_text(
        json.dumps(manifiesto, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    print(f"Salidas en {out}")


if __name__ == "__main__":
    main()
