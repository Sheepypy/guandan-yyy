package local.cardassist;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;

import java.io.InputStream;
import java.nio.FloatBuffer;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;

import ai.onnxruntime.OnnxTensor;
import ai.onnxruntime.OrtEnvironment;
import ai.onnxruntime.OrtSession;

final class LocalCardDetector implements AutoCloseable {
    private static final int SIZE = 640;
    private static final int AREA = SIZE * SIZE;
    private static final String RANKS = "3456789TJQKA2";
    private final OrtEnvironment environment = OrtEnvironment.getEnvironment();
    private final OrtSession session;
    private final String inputName;

    LocalCardDetector(Context context) throws Exception {
        try (InputStream model = context.getAssets().open("card_model.onnx");
             OrtSession.SessionOptions options = new OrtSession.SessionOptions()) {
            options.setIntraOpNumThreads(2);
            session = environment.createSession(model.readAllBytes(), options);
        }
        inputName = session.getInputNames().iterator().next();
    }

    private static final class Box {
        final float x1, y1, x2, y2, score;
        final int label;

        Box(float x1, float y1, float x2, float y2, float score, int label) {
            this.x1 = x1;
            this.y1 = y1;
            this.x2 = x2;
            this.y2 = y2;
            this.score = score;
            this.label = label;
        }

        float centerX() { return (x1 + x2) / 2; }
        String card() {
            if (label == 52) return "SB";
            if (label == 53) return "HR";
            return "" + "SHDC".charAt(label % 4) + RANKS.charAt(label / 4);
        }

        float overlap(Box other) {
            float intersection = Math.max(0, Math.min(x2, other.x2) - Math.max(x1, other.x1))
                    * Math.max(0, Math.min(y2, other.y2) - Math.max(y1, other.y1));
            return intersection / ((x2 - x1) * (y2 - y1)
                    + (other.x2 - other.x1) * (other.y2 - other.y1) - intersection);
        }
    }

    List<String> readHand(Bitmap image) throws Exception {
        int width = image.getWidth(), height = image.getHeight();
        float scale = (float) SIZE / Math.max(width, height);
        int w = Math.round(width * scale), h = Math.round(height * scale);
        int left = (SIZE - w) / 2, top = (SIZE - h) / 2;
        int[] pixels = new int[AREA];
        Bitmap square = Bitmap.createBitmap(SIZE, SIZE, Bitmap.Config.ARGB_8888);
        Bitmap scaled = Bitmap.createScaledBitmap(image, w, h, true);
        try {
            Canvas canvas = new Canvas(square);
            canvas.drawColor(Color.rgb(114, 114, 114));
            canvas.drawBitmap(scaled, left, top, new Paint());
            square.getPixels(pixels, 0, SIZE, 0, 0, SIZE, SIZE);
        } finally {
            if (scaled != image) scaled.recycle();
            square.recycle();
        }
        float[] rgb = new float[3 * AREA];
        for (int i = 0; i < AREA; i++) {
            rgb[i] = Color.red(pixels[i]) / 255f;
            rgb[AREA + i] = Color.green(pixels[i]) / 255f;
            rgb[2 * AREA + i] = Color.blue(pixels[i]) / 255f;
        }
        try (OnnxTensor tensor = OnnxTensor.createTensor(environment, FloatBuffer.wrap(rgb),
                     new long[]{1, 3, SIZE, SIZE});
             OrtSession.Result outputs = session.run(Collections.singletonMap(inputName, tensor))) {
            return decodeHand(((float[][][]) outputs.get(0).getValue())[0], scale, left, top, width, height);
        }
    }

    private static List<String> decodeHand(float[][] predictions, float scale, int left, int top,
                                            int width, int height) {
        List<Box> proposed = new ArrayList<>(), boxes = new ArrayList<>(), hand = new ArrayList<>();
        for (int i = 0; i < predictions[0].length; i++) {
            int label = 0;
            for (int c = 1; c < 54; c++) {
                if (predictions[c + 4][i] > predictions[label + 4][i]) label = c;
            }
            float score = predictions[label + 4][i];
            if (!(score >= .25f)) continue;
            float x = predictions[0][i] - left, y = predictions[1][i] - top;
            float halfWidth = predictions[2][i] / 2, halfHeight = predictions[3][i] / 2;
            if (halfWidth <= 0 || halfHeight <= 0) continue;
            proposed.add(new Box((x-halfWidth)/scale, (y-halfHeight)/scale,
                    (x+halfWidth)/scale, (y+halfHeight)/scale, score, label));
        }
        proposed.sort(Comparator.comparingDouble((Box b) -> b.score).reversed());
        for (Box box : proposed) {
            boolean duplicate = false;
            for (Box kept : boxes) {
                float threshold = box.label == kept.label ? .45f : .75f;
                if (box.overlap(kept) >= threshold) {
                    duplicate = true;
                    break;
                }
            }
            if (!duplicate) boxes.add(box);
            if (boxes.size() == 300) break;
        }
        for (Box box : boxes) {
            if (box.y1 >= height * .66 && box.y2 >= height * .85) hand.add(box);
        }
        for (int i = 0; i < hand.size(); i++) {
            Box lower = hand.get(i);
            for (Box box : boxes) {
                if (box.y1 < lower.y1 && Math.abs(box.centerX() - lower.centerX()) <= width * .018
                        && Math.abs(box.y2 - lower.y1) <= height * .025 && !hand.contains(box)) {
                    hand.add(box);
                }
            }
        }
        hand.sort(Comparator.comparingDouble(Box::centerX).thenComparingDouble(box -> box.y1));
        List<String> cards = new ArrayList<>();
        for (Box box : hand) cards.add(box.card());
        return cards;
    }

    @Override public void close() throws Exception { session.close(); }
}
