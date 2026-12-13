package py.fpuna.fusion.plugin;

import ij.IJ;
import ij.ImagePlus;
import ij.io.FileSaver;
import ij.process.ByteProcessor;
import ij.process.FloatProcessor;

import java.io.BufferedReader;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.PrintWriter;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Reconstruye imagenes fusionadas a partir de soluciones ya seleccionadas.
 *
 * <p>No ejecuta SMPSO ni modifica resultados formales. Por cada fila de la
 * seleccion (par, configuracion, corrida, semilla, criterio, r, mWTH, mBTH y
 * objetivos registrados) carga las imagenes del manifiesto con la misma
 * conversion a escala de grises que el batch, construye la misma
 * {@link SMPSO_TopHat_Fusion.FusionCache} con los limites de la corrida
 * formal, vuelve a evaluar entropia y SSIM con el codigo del optimizador y
 * guarda la imagen fusionada.</p>
 *
 * <p>Los pesos del CSV estan redondeados a nueve decimales, por lo que se
 * compara contra los objetivos registrados con una tolerancia, sin asumir
 * identidad bit a bit.</p>
 *
 * <p>Uso: {@code java -cp SMPSO_TopHat_Fusion.jar:ij.jar
 * py.fpuna.fusion.plugin.ReconstructionRunner --selection <csv>
 * --manifest <csv> --metadata <metadata.txt> --out <dir> [--tolerance 1e-6]}</p>
 */
public final class ReconstructionRunner {

    static final double DEFAULT_TOLERANCE = 1e-6;

    private ReconstructionRunner() {
    }

    /** Limites del espacio de decision leidos de metadata.txt de la corrida. */
    static final class Bounds {
        int rMin;
        int rMax;
        double mWthMin;
        double mWthMax;
        double mBthMin;
        double mBthMax;
    }

    /** Resultado de reconstruir una fila de la seleccion. */
    static final class Reconstruction {
        Map<String, String> row;
        double entropy;
        double ssim;
        double entropyDiff;
        double ssimDiff;
        boolean withinTolerance;
        String pngPath;
        String tifPath;
        String pngSha256;
    }

    public static void main(String[] args) throws Exception {
        Map<String, String> opts = parseArgs(args);
        Path selection = Paths.get(require(opts, "--selection"));
        Path manifest = Paths.get(require(opts, "--manifest"));
        Path metadata = Paths.get(require(opts, "--metadata"));
        Path out = Paths.get(require(opts, "--out"));
        double tolerance = opts.containsKey("--tolerance")
                ? Double.parseDouble(opts.get("--tolerance")) : DEFAULT_TOLERANCE;

        List<Reconstruction> results = run(selection, manifest, metadata, out, tolerance);
        int failures = 0;
        double maxEntropyDiff = 0.0;
        double maxSsimDiff = 0.0;
        for (Reconstruction r : results) {
            if (!r.withinTolerance) failures++;
            maxEntropyDiff = Math.max(maxEntropyDiff, Math.abs(r.entropyDiff));
            maxSsimDiff = Math.max(maxSsimDiff, Math.abs(r.ssimDiff));
        }
        System.out.printf(Locale.ROOT,
                "Reconstrucciones: %d; max |dif. entropia| = %.3e; max |dif. SSIM| = %.3e;"
                        + " fuera de tolerancia (%.1e): %d%n",
                results.size(), maxEntropyDiff, maxSsimDiff, tolerance, failures);
        if (failures > 0) {
            System.exit(2);
        }
    }

    static List<Reconstruction> run(Path selection, Path manifest, Path metadata, Path out,
                                    double tolerance) throws IOException {
        Bounds bounds = readBounds(metadata);
        Map<String, String[]> pairs = readManifest(manifest);
        List<Map<String, String>> rows = readCsv(selection);
        // Las rutas del manifiesto son relativas a la raiz del repositorio (directorio actual),
        // igual que en BatchRunner.
        Path base = Paths.get("").toAbsolutePath();
        Files.createDirectories(out);

        Map<String, SMPSO_TopHat_Fusion.FusionCache> caches =
                new HashMap<String, SMPSO_TopHat_Fusion.FusionCache>();
        List<Reconstruction> results = new ArrayList<Reconstruction>();
        for (Map<String, String> row : rows) {
            String pairId = row.get("pair_id");
            SMPSO_TopHat_Fusion.FusionCache cache = caches.get(pairId);
            if (cache == null) {
                String[] paths = pairs.get(pairId);
                if (paths == null) {
                    throw new IllegalArgumentException("El par " + pairId + " no esta en el manifiesto.");
                }
                FloatProcessor ct = loadGray(base.resolve(paths[0]).toFile(), "CT", pairId);
                FloatProcessor mri = loadGray(base.resolve(paths[1]).toFile(), "MRI", pairId);
                if (ct.getWidth() != mri.getWidth() || ct.getHeight() != mri.getHeight()) {
                    throw new IllegalArgumentException("Las imagenes de " + pairId
                            + " no tienen el mismo ancho y alto.");
                }
                cache = new SMPSO_TopHat_Fusion.FusionCache(ct, mri, bounds.rMin, bounds.rMax,
                        bounds.mWthMin, bounds.mWthMax, bounds.mBthMin, bounds.mBthMax);
                caches.put(pairId, cache);
                saveByte(ct, out.resolve(pairId + "_ct.png"));
                saveByte(mri, out.resolve(pairId + "_mri.png"));
            }
            results.add(reconstruct(cache, row, out, tolerance));
        }
        writeReport(results, out.resolve("reconstrucciones.csv"), tolerance);
        return results;
    }

    static Reconstruction reconstruct(SMPSO_TopHat_Fusion.FusionCache cache, Map<String, String> row,
                                      Path out, double tolerance) throws IOException {
        int r = Integer.parseInt(row.get("r"));
        double mWth = Double.parseDouble(row.get("m_wth"));
        double mBth = Double.parseDouble(row.get("m_bth"));
        // Misma ruta de evaluacion que usa el optimizador (incluye el clamp a los limites).
        SMPSO_TopHat_Fusion.Solution s = cache.evaluate(r, mWth, mBth);
        FloatProcessor fused = cache.fuse(s.r, s.mWth, s.mBth);

        Reconstruction rec = new Reconstruction();
        rec.row = row;
        rec.entropy = s.entropy;
        rec.ssim = s.ssim;
        rec.entropyDiff = s.entropy - Double.parseDouble(row.get("entropy_normalized"));
        rec.ssimDiff = s.ssim - Double.parseDouble(row.get("ssim_global_average"));
        rec.withinTolerance = Math.abs(rec.entropyDiff) <= tolerance
                && Math.abs(rec.ssimDiff) <= tolerance;

        String name = String.format(Locale.ROOT, "%s_%s_run%s_%s",
                row.get("pair_id"), row.get("config_id"), row.get("run"), row.get("criterio"));
        Path png = out.resolve(name + ".png");
        Path tif = out.resolve(name + ".tif");
        saveByte(fused, png);
        if (!new FileSaver(new ImagePlus(name, fused)).saveAsTiff(tif.toString())) {
            throw new IOException("No se pudo guardar " + tif);
        }
        rec.pngPath = png.getFileName().toString();
        rec.tifPath = tif.getFileName().toString();
        rec.pngSha256 = sha256(png);
        return rec;
    }

    /** Misma carga que BatchRunner: ImageJ + conversion controlada a 8 bits en float. */
    static FloatProcessor loadGray(File file, String label, String pairId) throws IOException {
        if (!file.isFile()) {
            throw new IOException("No se encontro la imagen " + label + " de " + pairId + ": " + file);
        }
        ImagePlus imp = IJ.openImage(file.getAbsolutePath());
        if (imp == null) {
            throw new IOException("No se pudo abrir la imagen " + label + " de " + pairId + ": " + file);
        }
        return SMPSO_TopHat_Fusion.toGrayFloat(imp);
    }

    /**
     * Guarda en 8 bits con el mismo redondeo que el histograma de entropia
     * (Math.round tras limitar a [0,255]), sin reescalar el contraste.
     */
    static void saveByte(FloatProcessor fp, Path path) throws IOException {
        float[] src = (float[]) fp.getPixels();
        byte[] dst = new byte[src.length];
        for (int i = 0; i < src.length; i++) {
            int v = (int) Math.round(SMPSO_TopHat_Fusion.clamp(src[i], 0.0, 255.0));
            dst[i] = (byte) v;
        }
        ByteProcessor bp = new ByteProcessor(fp.getWidth(), fp.getHeight(), dst);
        if (!new FileSaver(new ImagePlus(path.getFileName().toString(), bp)).saveAsPng(path.toString())) {
            throw new IOException("No se pudo guardar " + path);
        }
    }

    static Bounds readBounds(Path metadata) throws IOException {
        Map<String, String> values = new HashMap<String, String>();
        for (String line : Files.readAllLines(metadata, StandardCharsets.UTF_8)) {
            int colon = line.indexOf(':');
            if (colon > 0) {
                values.put(line.substring(0, colon).trim(), line.substring(colon + 1).trim());
            }
        }
        double[] radius = range(values, "radius_range");
        double[] wth = range(values, "white_top_hat_weight_range");
        double[] bth = range(values, "black_top_hat_weight_range");
        Bounds b = new Bounds();
        b.rMin = (int) radius[0];
        b.rMax = (int) radius[1];
        b.mWthMin = wth[0];
        b.mWthMax = wth[1];
        b.mBthMin = bth[0];
        b.mBthMax = bth[1];
        return b;
    }

    private static double[] range(Map<String, String> values, String key) {
        String v = values.get(key);
        if (v == null) {
            throw new IllegalArgumentException("Falta " + key + " en metadata.txt");
        }
        String[] parts = v.replace("[", "").replace("]", "").split(",");
        return new double[]{Double.parseDouble(parts[0].trim()), Double.parseDouble(parts[1].trim())};
    }

    static Map<String, String[]> readManifest(Path manifest) throws IOException {
        Map<String, String[]> pairs = new HashMap<String, String[]>();
        for (Map<String, String> row : readCsv(manifest)) {
            pairs.put(row.get("pair_id"), new String[]{row.get("ct_path"), row.get("mri_path")});
        }
        return pairs;
    }

    /** CSV simple sin comillas (formato de los CSV del proyecto). */
    static List<Map<String, String>> readCsv(Path path) throws IOException {
        List<Map<String, String>> rows = new ArrayList<Map<String, String>>();
        BufferedReader reader = Files.newBufferedReader(path, StandardCharsets.UTF_8);
        try {
            String header = reader.readLine();
            if (header == null) return rows;
            String[] names = header.split(",", -1);
            String line;
            while ((line = reader.readLine()) != null) {
                if (line.trim().isEmpty()) continue;
                String[] cells = line.split(",", -1);
                Map<String, String> row = new LinkedHashMap<String, String>();
                for (int i = 0; i < names.length; i++) {
                    row.put(names[i].trim(), i < cells.length ? cells[i].trim() : "");
                }
                rows.add(row);
            }
        } finally {
            reader.close();
        }
        return rows;
    }

    private static void writeReport(List<Reconstruction> results, Path path, double tolerance)
            throws IOException {
        PrintWriter w = new PrintWriter(Files.newBufferedWriter(path, StandardCharsets.UTF_8));
        try {
            w.println("pair_id,config_id,rol,run,seed,criterio,r,m_wth,m_bth,"
                    + "entropy_csv,entropy_reconstruida,dif_entropy,"
                    + "ssim_csv,ssim_reconstruido,dif_ssim,tolerancia,dentro_tolerancia,"
                    + "imagen_png,imagen_tif,sha256_png");
            for (Reconstruction r : results) {
                Map<String, String> row = r.row;
                w.printf(Locale.ROOT, "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%.12f,%.3e,%s,%.12f,%.3e,%.1e,%s,%s,%s,%s%n",
                        row.get("pair_id"), row.get("config_id"), get(row, "rol"), row.get("run"),
                        row.get("seed"), row.get("criterio"), row.get("r"), row.get("m_wth"),
                        row.get("m_bth"), row.get("entropy_normalized"), r.entropy, r.entropyDiff,
                        row.get("ssim_global_average"), r.ssim, r.ssimDiff, tolerance,
                        r.withinTolerance, r.pngPath, r.tifPath, r.pngSha256);
            }
        } finally {
            w.close();
        }
    }

    private static String get(Map<String, String> row, String key) {
        String v = row.get(key);
        return v == null ? "" : v;
    }

    static String sha256(Path path) throws IOException {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            InputStream in = Files.newInputStream(path);
            try {
                byte[] buf = new byte[1 << 16];
                int n;
                while ((n = in.read(buf)) > 0) md.update(buf, 0, n);
            } finally {
                in.close();
            }
            StringBuilder sb = new StringBuilder();
            for (byte b : md.digest()) sb.append(String.format("%02x", b));
            return sb.toString();
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    private static Map<String, String> parseArgs(String[] args) {
        Map<String, String> opts = new HashMap<String, String>();
        for (int i = 0; i + 1 < args.length; i += 2) {
            opts.put(args[i], args[i + 1]);
        }
        return opts;
    }

    private static String require(Map<String, String> opts, String key) {
        String v = opts.get(key);
        if (v == null) {
            throw new IllegalArgumentException("Falta el argumento " + key);
        }
        return v;
    }
}
