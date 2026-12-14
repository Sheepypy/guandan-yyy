package local.cardassist;

import android.content.Context;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.FloatBuffer;
import java.util.Collections;

import ai.onnxruntime.OnnxTensor;
import ai.onnxruntime.OrtEnvironment;
import ai.onnxruntime.OrtException;
import ai.onnxruntime.OrtSession;

public final class LocalCardDetector implements AutoCloseable {
    private final OrtEnvironment environment = OrtEnvironment.getEnvironment();
    private final OrtSession cards;
    private final OrtSession levels;
    private final PyObject game;
    private long cardInferenceNs;
    private long ocrInferenceNs;

    LocalCardDetector(Context context) throws Exception {
        synchronized (Python.class) {
            if (!Python.isStarted()) Python.start(new AndroidPlatform(context));
        }
        cards = load(context, "card_model.onnx");
        OrtSession ocr = null;
        try {
            ocr = load(context, "level_rec.onnx");
            levels = ocr;
            try (InputStream templates = context.getAssets().open("opening-glyph-model-v3.npz")) {
                game = Python.getInstance().getModule("device_game").callAttr("DeviceGame", this,
                        templates.readAllBytes());
            }
        } catch (Exception error) {
            if (ocr != null) ocr.close();
            cards.close();
            throw error;
        }
    }

    private OrtSession load(Context context, String asset) throws Exception {
        try (InputStream input = context.getAssets().open(asset);
             OrtSession.SessionOptions options = new OrtSession.SessionOptions()) {
            options.setIntraOpNumThreads(2);
            return environment.createSession(input.readAllBytes(), options);
        }
    }

    public String getMetadata(boolean ocr, String key) throws OrtException {
        return (ocr ? levels : cards).getMetadata().getCustomMetadata().get(key);
    }

    public byte[] runTensor(boolean ocr, int height, int width, byte[] inputBytes) throws OrtException {
        OrtSession session = ocr ? levels : cards;
        FloatBuffer input = ByteBuffer.wrap(inputBytes)
                .order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer();
        try (OnnxTensor tensor = OnnxTensor.createTensor(environment, input, new long[]{1, 3, height, width})) {
            long started = System.nanoTime();
            try (OrtSession.Result output = session.run(Collections.singletonMap(session.getInputNames().iterator().next(), tensor))) {
                long duration = System.nanoTime() - started;
                if (ocr) ocrInferenceNs += duration; else cardInferenceNs += duration;
                FloatBuffer values = ((OnnxTensor) output.get(0)).getFloatBuffer();
                ByteBuffer bytes = ByteBuffer.allocate(values.remaining() * Float.BYTES).order(ByteOrder.LITTLE_ENDIAN);
                bytes.asFloatBuffer().put(values);
                return bytes.array();
            }
        }
    }

    String capture(byte[] jpeg, boolean opening) {
        cardInferenceNs = 0;
        ocrInferenceNs = 0;
        return game.callAttr("capture", jpeg, opening).toString();
    }

    long cardInferenceMs() { return cardInferenceNs / 1_000_000; }
    long ocrInferenceMs() { return ocrInferenceNs / 1_000_000; }

    @Override public void close() throws Exception {
        try { levels.close(); }
        finally { cards.close(); }
    }
}
