package local.cardassist;

import android.content.SharedPreferences;
import android.util.Log;

import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashSet;
import java.util.Set;

/** Finds the capture backend without asking the user for an exact address. */
final class ServerFinder {
    static final int DISCOVERY_PORT = 8014;
    static final String PROBE = "GUANDAN_CAPTURE?";
    static final String REPLY_PREFIX = "GUANDAN_CAPTURE ";
    private static final String[] USB_FALLBACKS = {
            "http://127.0.0.1:8013", "http://127.0.0.1:8012", "http://127.0.0.1:8011"};

    private ServerFinder() {}

    static String normalize(String address) {
        String value = address.trim().replaceAll("/+$", "");
        if (!value.startsWith("http")) value = "http://" + value;
        return value;
    }

    /** Saved address first, then the usual USB forwarding ports. */
    static String[] candidates(SharedPreferences prefs) {
        Set<String> list = new LinkedHashSet<>();
        String saved = prefs.getString("server", "");
        if (saved != null && !saved.trim().isEmpty()) list.add(normalize(saved));
        for (String usb : USB_FALLBACKS) list.add(usb);
        return list.toArray(new String[0]);
    }

    /** First address whose health endpoint answers, trying LAN discovery after the direct ones. */
    static String find(SharedPreferences prefs) {
        for (String candidate : candidates(prefs)) {
            if (healthy(candidate)) return candidate;
        }
        String discovered = discover();
        if (discovered != null && healthy(discovered)) return discovered;
        return null;
    }

    static boolean healthy(String base) {
        HttpURLConnection link = null;
        try {
            link = (HttpURLConnection) new URL(base + "/api/mobile/health").openConnection();
            link.setConnectTimeout(1500);
            link.setReadTimeout(1500);
            return link.getResponseCode() == 200;
        } catch (Exception error) {
            return false;
        } finally {
            if (link != null) link.disconnect();
        }
    }

    /** Broadcasts on the LAN; the backend answers with its HTTP port. Null when nobody answers. */
    static String discover() {
        DatagramSocket socket = null;
        try {
            socket = new DatagramSocket();
            socket.setBroadcast(true);
            socket.setSoTimeout(1500);
            byte[] probe = PROBE.getBytes(StandardCharsets.UTF_8);
            socket.send(new DatagramPacket(probe, probe.length,
                    InetAddress.getByName("255.255.255.255"), DISCOVERY_PORT));
            byte[] buffer = new byte[256];
            DatagramPacket reply = new DatagramPacket(buffer, buffer.length);
            socket.receive(reply);
            String message = new String(reply.getData(), 0, reply.getLength(), StandardCharsets.UTF_8).trim();
            if (!message.startsWith(REPLY_PREFIX)) return null;
            int port = Integer.parseInt(message.substring(REPLY_PREFIX.length()).trim());
            return "http://" + reply.getAddress().getHostAddress() + ":" + port;
        } catch (Exception error) {
            Log.w("CardCapture", "LAN discovery unavailable", error);
            return null;
        } finally {
            if (socket != null) socket.close();
        }
    }
}
