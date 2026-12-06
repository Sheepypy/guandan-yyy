package local.cardassist;

import android.content.Context;
import android.util.Base64;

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
                        Base64.encodeToString(templates.readAllBytes(), Base64.NO_WRAP));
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

    public String runTensor(boolean ocr, int height, int width, String encoded) throws OrtException {
        OrtSession session = ocr ? levels : cards;
        FloatBuffer input = ByteBuffer.wrap(Base64.decode(encoded, Base64.DEFAULT))
                .order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer();
        try (OnnxTensor tensor = OnnxTensor.createTensor(environment, input, new long[]{1, 3, height, width});
             OrtSession.Result output = session.run(Collections.singletonMap(session.getInputNames().iterator().next(), tensor))) {
            FloatBuffer values = ((OnnxTensor) output.get(0)).getFloatBuffer();
            ByteBuffer bytes = ByteBuffer.allocate(values.remaining() * Float.BYTES).order(ByteOrder.LITTLE_ENDIAN);
            bytes.asFloatBuffer().put(values);
            return Base64.encodeToString(bytes.array(), Base64.NO_WRAP);
        }
    }

    String capture(byte[] jpeg, boolean opening) {
        return game.callAttr("capture", Base64.encodeToString(jpeg, Base64.NO_WRAP), opening).toString();
    }

    @Override public void close() throws Exception {
        try { levels.close(); }
        finally { cards.close(); }
    }
}
