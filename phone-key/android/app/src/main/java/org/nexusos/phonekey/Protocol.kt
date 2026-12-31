package org.nexusos.phonekey

import org.json.JSONArray
import org.json.JSONObject
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64
import java.util.Locale
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/**
 * The NexusOS Phone Key wire protocol, byte for byte as nexus-authd builds it
 * (authentication/nexus_auth: pairing.py, challenges.py, service.request_message).
 * No Android APIs here, so it is unit-tested on the JVM against vectors from the Python side.
 */
object Protocol {
    const val PAIR_DOMAIN = "NEXUSOS-PHONE-KEY-PAIR-V1\n"
    const val CHALLENGE_DOMAIN = "NEXUSOS-PHONE-KEY-CHALLENGE-V1\n"
    const val REQUEST_DOMAIN = "NEXUSOS-PHONE-KEY-REQUEST-V1"
    const val QR_PREFIX = "nexusos-phonekey:"
    const val PROXIMITY_UUID = "6e657875-736f-5320-7068-6f6e656b6579"
    const val PROXIMITY_WINDOW = 30L

    private val random = SecureRandom()

    fun b64e(data: ByteArray): String = Base64.getUrlEncoder().withoutPadding().encodeToString(data)

    fun b64d(text: String): ByteArray = Base64.getUrlDecoder().decode(text.trimEnd('=').replace('+', '-').replace('/', '_'))

    fun hex(data: ByteArray): String = data.joinToString("") { String.format(Locale.US, "%02x", it) }

    fun sha256(data: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(data)

    fun hmac(key: ByteArray, data: ByteArray): ByteArray =
        Mac.getInstance("HmacSHA256").run { init(SecretKeySpec(key, "HmacSHA256")); doFinal(data) }

    fun randomBytes(n: Int): ByteArray = ByteArray(n).also { random.nextBytes(it) }

    /** Python's `json.dumps(value, sort_keys=True, separators=(",", ":"))` (ensure_ascii=True). */
    fun canonical(value: Any?): String = StringBuilder().also { write(it, value) }.toString()

    private fun write(out: StringBuilder, value: Any?) {
        when (value) {
            null, JSONObject.NULL -> out.append("null")
            is Boolean -> out.append(if (value) "true" else "false")
            is Int, is Long -> out.append(value.toString())
            is Double -> out.append(pyFloat(value))
            is Float -> out.append(pyFloat(value.toDouble()))
            is String -> string(out, value)
            is JSONObject -> obj(out, value.keys().asSequence().associateWith { value.get(it) })
            is Map<*, *> -> obj(out, value.entries.associate { it.key.toString() to it.value })
            is JSONArray -> list(out, (0 until value.length()).map { value.get(it) })
            is List<*> -> list(out, value)
            is Number -> out.append(value.toString())
            else -> throw IllegalArgumentException("can't encode ${value::class.java}")
        }
    }

    private fun obj(out: StringBuilder, map: Map<String, Any?>) {
        out.append('{')
        map.keys.sorted().forEachIndexed { i, k ->
            if (i > 0) out.append(',')
            string(out, k)
            out.append(':')
            write(out, map[k])
        }
        out.append('}')
    }

    private fun list(out: StringBuilder, items: List<*>) {
        out.append('[')
        items.forEachIndexed { i, v -> if (i > 0) out.append(','); write(out, v) }
        out.append(']')
    }

    /** repr() of a Python float as json.dumps writes it (shortest round-trip form). */
    private fun pyFloat(d: Double): String {
        if (d == Math.floor(d) && !d.isInfinite() && Math.abs(d) < 1e16) return String.format(Locale.US, "%.1f", d)
        return d.toString().replace("E", "e+").replace("e+-", "e-")
    }

    private fun string(out: StringBuilder, s: String) {
        out.append('"')
        for (c in s) {
            when (c) {
                '"' -> out.append("\\\"")
                '\\' -> out.append("\\\\")
                '\n' -> out.append("\\n")
                '\r' -> out.append("\\r")
                '\t' -> out.append("\\t")
                '\b' -> out.append("\\b")
                '\u000c' -> out.append("\\f")
                else -> if (c.code < 0x20 || c.code > 0x7e) out.append(String.format(Locale.US, "\\u%04x", c.code)) else out.append(c)
            }
        }
        out.append('"')
    }

    // ------------------------------------------------------------------ pairing
    data class PairingCode(
        val id: String,
        val secret: ByteArray,
        val fingerprint: String,
        val pcName: String,
        val user: String,
        val hosts: List<String>,
        val port: Int,
        val expires: Long,
    )

    /** The QR code shown by the Command Center; null when it isn't a NexusOS pairing code. */
    fun parseQr(text: String, nowSeconds: Long): PairingCode? {
        if (!text.startsWith(QR_PREFIX)) return null
        val o = try { JSONObject(String(b64d(text.removePrefix(QR_PREFIX)), Charsets.UTF_8)) } catch (_: Exception) { return null }
        if (o.optInt("v") != 1) return null
        val fp = o.optString("fp").lowercase(Locale.US)
        if (!Regex("^[0-9a-f]{64}$").matches(fp)) return null
        val hosts = o.optJSONArray("h")?.let { a -> (0 until a.length()).map { a.getString(it) } }.orEmpty()
            .filter { Regex("^[0-9a-fA-F:.]{2,45}$").matches(it) }
        val secret = try { b64d(o.optString("s")) } catch (_: Exception) { return null }
        val expires = o.optLong("e")
        if (secret.size < 16 || hosts.isEmpty() || expires < nowSeconds) return null
        return PairingCode(o.getString("id"), secret, fp, o.optString("pc"), o.optString("u"), hosts, o.optInt("p", 47820), expires)
    }

    fun transcript(sessionId: String, pcId: String, offer: Map<String, Any?>): ByteArray {
        @Suppress("UNCHECKED_CAST")
        val features = (offer["features"] as? List<String>).orEmpty().sorted()
        val body = mapOf(
            "id" to sessionId,
            "pc_id" to pcId,
            "name" to (offer["name"] ?: ""),
            "platform" to (offer["platform"] ?: ""),
            "device_key" to (offer["device_key"] ?: ""),
            "approval_key" to (offer["approval_key"] ?: ""),
            "proximity" to !(offer["proximity_secret"] as? String).isNullOrEmpty(),
            "features" to features,
        )
        return (PAIR_DOMAIN + canonical(body)).toByteArray(Charsets.UTF_8)
    }

    fun proof(secret: ByteArray, data: ByteArray): String = b64e(hmac(secret, data))

    /** The 6 digits both screens show; the phone computes them itself to compare. */
    fun confirmCode(secret: ByteArray, data: ByteArray): String {
        val d = hmac(secret, "confirm-code\n".toByteArray() + data)
        var n = 0L
        for (i in 0 until 8) n = (n shl 8) or (d[i].toLong() and 0xff)
        return String.format(Locale.US, "%06d", java.lang.Long.remainderUnsigned(n, 1_000_000L))
    }

    fun statusProof(secret: ByteArray, sessionId: String): String =
        proof(secret, "status\n".toByteArray() + sessionId.toByteArray(Charsets.UTF_8))

    // ------------------------------------------------------------------ signed requests
    fun requestMessage(method: String, path: String, deviceId: String, ts: String, nonce: String, body: ByteArray): ByteArray =
        listOf(REQUEST_DOMAIN, method.uppercase(Locale.US), path, deviceId, ts, nonce, hex(sha256(body)))
            .joinToString("\n").toByteArray(Charsets.UTF_8)

    fun timestamp(millis: Long): String = String.format(Locale.US, "%d.%03d", millis / 1000, millis % 1000)

    fun nonce(): String = b64e(randomBytes(18))

    // ------------------------------------------------------------------ challenges
    data class Challenge(
        val id: String,
        val pcId: String,
        val pcName: String,
        val uid: Int,
        val user: String,
        val deviceId: String,
        val session: String,
        val expiresAt: Double,
        val payload: ByteArray,
    )

    /**
     * Read a challenge from the computer and check, before anything is signed, that it is for
     * this pairing: the pinned computer, this phone, the paired account, a known session type,
     * not expired, and that the bytes to sign are exactly the fields shown.
     */
    fun checkChallenge(json: JSONObject, pc: PairedPc, nowSeconds: Double): Challenge {
        val payload = b64d(json.getString("payload"))
        val prefix = CHALLENGE_DOMAIN.toByteArray()
        require(payload.size > prefix.size && payload.copyOfRange(0, prefix.size).contentEquals(prefix)) { "not a challenge" }
        val signed = JSONObject(String(payload.copyOfRange(prefix.size, payload.size), Charsets.UTF_8))
        val c = Challenge(
            id = signed.getString("id"),
            pcId = signed.getString("pc_id"),
            pcName = signed.getString("pc_name"),
            uid = signed.getInt("uid"),
            user = signed.getString("user"),
            deviceId = signed.getString("device_id"),
            session = signed.getString("session"),
            expiresAt = signed.getDouble("expires_at"),
            payload = payload,
        )
        require(json.getString("id") == c.id) { "challenge mismatch" }
        require(c.pcId == pc.fingerprint) { "challenge from another computer" }
        require(c.deviceId == pc.deviceId) { "challenge for another phone" }
        require(c.user == pc.user) { "challenge for another account" }
        require(c.session in setOf("lock", "login", "remote")) { "unknown request" }
        require(c.expiresAt > nowSeconds) { "request expired" }
        return c
    }

    // ------------------------------------------------------------------ proximity
    /** 12 bytes advertised as BLE service data (scan response); rotates every 30 seconds. */
    fun proximityToken(secret: ByteArray, window: Long): ByteArray {
        val w = ByteArray(8) { i -> (window ushr (56 - 8 * i)).toByte() }
        return hmac(secret, "nexus-proximity".toByteArray() + w).copyOf(12)
    }

    // ------------------------------------------------------------------ phone camera
    const val CAMERA_START = "/v1/camera/start"
    const val MAX_FRAME = 1024 * 1024

    /** First line on the camera connection: the one-time token from [CAMERA_START]. */
    fun cameraHello(token: String, rotation: Int, mirror: Boolean): ByteArray =
        (JSONObject().put("token", token).put("rotation", rotation).put("mirror", mirror).toString() + "\n").toByteArray()

    /** Each picture: 4-byte big-endian length, then the JPEG. Length 0 ends the stream. */
    fun frameHeader(length: Int): ByteArray {
        require(length in 0..MAX_FRAME) { "frame too large" }
        return byteArrayOf((length ushr 24).toByte(), (length ushr 16).toByte(), (length ushr 8).toByte(), length.toByte())
    }

    /**
     * Clockwise degrees the computer turns each picture so it is upright: the sensor's mounting
     * ([sensorDegrees]) against how the phone is held ([deviceDegrees], 0 = portrait).
     */
    fun cameraRotation(sensorDegrees: Int, deviceDegrees: Int, front: Boolean): Int =
        if (front) (sensorDegrees + deviceDegrees) % 360 else (sensorDegrees - deviceDegrees + 360) % 360

    /**
     * YUV_420_888 planes → NV21 (Y, then interleaved V/U), whatever the row and pixel strides.
     */
    fun nv21(
        width: Int, height: Int,
        y: ByteArray, yRowStride: Int,
        u: ByteArray, v: ByteArray, uvRowStride: Int, uvPixelStride: Int,
    ): ByteArray {
        val out = ByteArray(width * height * 3 / 2)
        var o = 0
        for (row in 0 until height) {
            System.arraycopy(y, row * yRowStride, out, o, width)
            o += width
        }
        for (row in 0 until height / 2) {
            for (col in 0 until width / 2) {
                val i = row * uvRowStride + col * uvPixelStride
                out[o++] = v[i]
                out[o++] = u[i]
            }
        }
        return out
    }
}

/** A computer this phone is paired with (one Linux account on it). */
data class PairedPc(
    val pairingId: String,
    val fingerprint: String,
    val pcName: String,
    val user: String,
    val hosts: List<String>,
    val port: Int,
    val deviceId: String,
    val proximity: Boolean,
) {
    fun toJson(): JSONObject = JSONObject()
        .put("pairing_id", pairingId).put("fp", fingerprint).put("pc", pcName).put("user", user)
        .put("hosts", JSONArray(hosts)).put("port", port).put("device_id", deviceId).put("proximity", proximity)

    companion object {
        fun fromJson(o: JSONObject) = PairedPc(
            o.getString("pairing_id"), o.getString("fp"), o.getString("pc"), o.getString("user"),
            o.getJSONArray("hosts").let { a -> (0 until a.length()).map { a.getString(it) } },
            o.getInt("port"), o.getString("device_id"), o.optBoolean("proximity"),
        )
    }
}
