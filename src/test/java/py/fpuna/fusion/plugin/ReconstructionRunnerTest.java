package py.fpuna.fusion.plugin;

import ij.process.FloatProcessor;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class ReconstructionRunnerTest {

    @TempDir
    Path tmp;

    @Test
    void readsDecisionBoundsFromRunMetadata() throws IOException {
        Path metadata = tmp.resolve("metadata.txt");
        Files.write(metadata, Arrays.asList(
                "radius_range: [1,15]",
                "white_top_hat_weight_range: [0.35,2.0]",
                "black_top_hat_weight_range: [0.35,2.0]"), StandardCharsets.UTF_8);
        ReconstructionRunner.Bounds b = ReconstructionRunner.readBounds(metadata);
        assertEquals(1, b.rMin);
        assertEquals(15, b.rMax);
        assertEquals(0.35, b.mWthMin, 0.0);
        assertEquals(2.0, b.mBthMax, 0.0);
    }

    @Test
    void reconstructionMatchesOptimizerEvaluationAndFlagsMismatch() throws IOException {
        FloatProcessor ct = pattern(24, 20, 0);
        FloatProcessor mri = pattern(24, 20, 7);
        SMPSO_TopHat_Fusion.FusionCache cache =
                new SMPSO_TopHat_Fusion.FusionCache(ct, mri, 1, 3, 0.35, 2.0, 0.35, 2.0);
        SMPSO_TopHat_Fusion.Solution expected = cache.evaluate(2, 1.25, 0.5);

        Map<String, String> ok = row(expected.entropy, expected.ssim);
        ReconstructionRunner.Reconstruction rec =
                ReconstructionRunner.reconstruct(cache, ok, tmp, 1e-9);
        assertEquals(0.0, rec.entropyDiff, 0.0);
        assertEquals(0.0, rec.ssimDiff, 0.0);
        assertTrue(rec.withinTolerance);
        assertTrue(Files.isRegularFile(tmp.resolve(rec.pngPath)));
        assertTrue(Files.isRegularFile(tmp.resolve(rec.tifPath)));
        assertEquals(64, rec.pngSha256.length());

        Map<String, String> wrong = row(expected.entropy + 1e-3, expected.ssim);
        assertFalse(ReconstructionRunner.reconstruct(cache, wrong, tmp, 1e-6).withinTolerance);
    }

    @Test
    void readsSimpleCsvWithEmptyTrailingCells() throws IOException {
        Path csv = tmp.resolve("s.csv");
        Files.write(csv, Arrays.asList("a,b,c", "1,2,", "3,4,x;y"), StandardCharsets.UTF_8);
        List<Map<String, String>> rows = ReconstructionRunner.readCsv(csv);
        assertEquals(2, rows.size());
        assertEquals("", rows.get(0).get("c"));
        assertEquals("x;y", rows.get(1).get("c"));
    }

    private static Map<String, String> row(double entropy, double ssim) {
        Map<String, String> r = new LinkedHashMap<String, String>();
        r.put("pair_id", "sintetico");
        r.put("config_id", "P4_G10");
        r.put("rol", "prueba");
        r.put("run", "1");
        r.put("seed", "42");
        r.put("criterio", "bellman_zadeh");
        r.put("r", "2");
        r.put("m_wth", "1.25");
        r.put("m_bth", "0.5");
        r.put("entropy_normalized", String.format(Locale.ROOT, "%.17g", entropy));
        r.put("ssim_global_average", String.format(Locale.ROOT, "%.17g", ssim));
        return r;
    }

    private static FloatProcessor pattern(int w, int h, int shift) {
        float[] px = new float[w * h];
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                px[y * w + x] = (float) ((x * 11 + y * 5 + shift * 3 + ((x + shift) % 4 == 0 ? 90 : 0)) % 256);
            }
        }
        return new FloatProcessor(w, h, px);
    }
}
