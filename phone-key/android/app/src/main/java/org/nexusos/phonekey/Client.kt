package org.nexusos.phonekey

import android.annotation.SuppressLint
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.URL
import java.security.cert.X509Certificate
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLPeerUnverifiedException
import javax.net.ssl.SSLSocket
import javax.net.ssl.X509TrustManager

/**
 * HTTPS to a NexusOS computer's Phone Key service. The computer's certificate is self-signed;
 * it is trusted only if its SHA-256 matches the fingerprint from the pairing QR code, so no
 * certificate authority and no other server can stand in for it. Only private-network and
 * link-local addresses are contacted.
 */
class Client(private val fingerprint: String, private val hosts: List<String>, private val port: Int) {
    class Refused(message: String, val status: Int) : IOException(message)

    private val context: SSLContext = SSLContext.getInstance("TLS").apply {
        init(null, arrayOf(PinnedTrust(fingerprint)), null)
    }

    // Not a CA check on purpose: the only certificate accepted is the exact one paired by QR code.
    @SuppressLint("CustomX509TrustManager")
    private class PinnedTrust(val fp: String) : X509TrustManager {
        override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) =
            throw SSLPeerUnverifiedException("no client certificates")

        override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
            val leaf = chain?.firstOrNull() ?: throw SSLPeerUnverifiedException("no certificate")
            if (Protocol.hex(Protocol.sha256(leaf.encoded)) != fp) throw SSLPeerUnverifiedException("this is not your computer")
        }

        override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
    }

    private var lastGood: String? = null

    /** POST/GET JSON; returns `result`. Throws [Refused] with the computer's reason. */
    fun call(method: String, path: String, body: ByteArray = ByteArray(0), headers: Map<String, String> = emptyMap()): JSONObject {
        var last: Exception = IOException("computer not reachable")
        for (host in listOfNotNull(lastGood) + hosts.filter { it != lastGood }) {
            if (!privateAddress(host)) continue
            try {
                val out = request(host, method, path, body, headers)
                lastGood = host
                return out
            } catch (e: Refused) {
                throw e
            } catch (e: IOException) {
                last = e
            }
        }
        throw last
    }

    private fun request(host: String, method: String, path: String, body: ByteArray, headers: Map<String, String>): JSONObject {
        val h = if (host.contains(':')) "[$host]" else host
        val conn = URL("https://$h:$port$path").openConnection() as HttpsURLConnection
        conn.sslSocketFactory = context.socketFactory
        conn.hostnameVerifier = javax.net.ssl.HostnameVerifier { _, _ -> true } // identity = pinned certificate above
        conn.connectTimeout = 4000
        conn.readTimeout = 10000
        conn.requestMethod = method
        conn.useCaches = false
        for ((k, v) in headers) conn.setRequestProperty(k, v)
        if (method == "POST") {
            conn.doOutput = true
            conn.setRequestProperty("Content-Type", "application/json")
            conn.setFixedLengthStreamingMode(body.size)
            conn.outputStream.use { it.write(body) }
        }
        try {
            val status = conn.responseCode
            val stream = if (status in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.use { it.readBytes().decodeToString() }.orEmpty()
            val reply = try { JSONObject(text) } catch (_: Exception) { JSONObject() }
            if (status != HttpURLConnection.HTTP_OK || !reply.optBoolean("ok")) {
                throw Refused(reply.optString("error", "refused ($status)"), status)
            }
            return reply.optJSONObject("result") ?: JSONObject()
        } finally {
            conn.disconnect()
        }
    }

    /** TLS to another port of the computer (the phone camera), checked against the same pinned certificate. */
    fun socket(port: Int): SSLSocket {
        var last: Exception = IOException("computer not reachable")
        for (host in listOfNotNull(lastGood) + hosts.filter { it != lastGood }) {
            if (!privateAddress(host)) continue
            val s = context.socketFactory.createSocket() as SSLSocket
            try {
                s.connect(InetSocketAddress(host, port), 4000)
                s.soTimeout = 10000
                s.startHandshake() // PinnedTrust refuses any other certificate here
                lastGood = host
                return s
            } catch (e: IOException) {
                runCatching { s.close() }
                last = e
            }
        }
        throw last
    }

    /** A request signed with this phone's device key for [pc]. */
    fun signed(pc: PairedPc, method: String, path: String, payload: JSONObject? = null): JSONObject {
        val body = payload?.toString()?.toByteArray() ?: ByteArray(0)
        val ts = Protocol.timestamp(System.currentTimeMillis())
        val nonce = Protocol.nonce()
        val sig = Keys.signRequest(pc.pairingId, Protocol.requestMessage(method, path, pc.deviceId, ts, nonce, body))
        return call(method, path, body, mapOf(
            "X-Nexus-Device" to pc.deviceId, "X-Nexus-Time" to ts, "X-Nexus-Nonce" to nonce, "X-Nexus-Signature" to sig,
        ))
    }

    companion object {
        fun forPc(pc: PairedPc) = Client(pc.fingerprint, pc.hosts, pc.port)

        fun privateAddress(host: String): Boolean = try {
            val a = InetAddress.getByName(host) // a literal address: no DNS lookup
            a.isSiteLocalAddress || a.isLinkLocalAddress || a.isLoopbackAddress ||
                (a.address.size == 16 && (a.address[0].toInt() and 0xfe) == 0xfc) // IPv6 ULA
        } catch (_: Exception) {
            false
        }
    }
}
