package org.nexusos.phonekey

import android.content.Context
import android.os.Build
import org.json.JSONArray
import org.json.JSONObject

/**
 * Pairing with a computer (Command Center → Users & Sign-in → Add phone):
 *  1. read the QR code (computer fingerprint, one-time secret, account, addresses);
 *  2. create this pairing's two Keystore keys and a proximity secret;
 *  3. send the public keys over pinned TLS with an HMAC proof and a signature from each key;
 *  4. show the 6-digit code (computed here, so a tampered reply is noticed);
 *  5. wait until the owner confirms on the computer.
 */
class Pairing(private val ctx: Context, val code: Protocol.PairingCode) {
    val pairingId: String = Protocol.b64e(Protocol.randomBytes(12))
    private val client = Client(code.fingerprint, code.hosts, code.port)
    private val proximitySecret = Protocol.randomBytes(32)
    var confirmCode: String = ""
        private set

    private var offer: Map<String, Any?> = emptyMap()
    private var transcript = ByteArray(0)

    /** Step 2: create the keys; returns the bytes the approval key must sign (after the fingerprint/PIN). */
    fun prepare(): ByteArray {
        val (deviceKey, approvalKey) = Keys.create(ctx, pairingId)
        offer = mapOf(
            "name" to (Build.MODEL ?: "Android phone"),
            "platform" to "Android ${Build.VERSION.RELEASE}",
            "device_key" to deviceKey,
            "approval_key" to approvalKey,
            "proximity_secret" to Protocol.b64e(proximitySecret),
            "features" to listOf("proximity", "remote"),
        )
        transcript = Protocol.transcript(code.id, code.fingerprint, offer)
        return transcript
    }

    /** Steps 3–4, with the approval key's signature over [prepare]'s bytes. Returns the 6-digit code. */
    fun send(approvalSignature: String): String {
        try {
            val body = JSONObject()
                .put("id", code.id)
                .put("mac", Protocol.proof(code.secret, transcript))
                .put("device_sig", Keys.signRequest(pairingId, transcript))
                .put("approval_sig", approvalSignature)
            for ((k, v) in offer) body.put(k, if (v is List<*>) JSONArray(v) else v)
            val reply = client.call("POST", "/v1/pair", body.toString().toByteArray())
            confirmCode = Protocol.confirmCode(code.secret, transcript)
            if (reply.optString("code") != confirmCode) throw IllegalStateException("the computer answered with a different code")
            return confirmCode
        } catch (e: Exception) {
            Keys.delete(pairingId)
            throw e
        }
    }

    /** Step 5: poll once. Returns the saved pairing when the owner has confirmed, null while waiting. */
    fun poll(): PairedPc? {
        val r = client.call("POST", "/v1/pair/status", JSONObject()
            .put("id", code.id).put("mac", Protocol.statusProof(code.secret, code.id)).toString().toByteArray())
        return when (r.optString("state")) {
            "paired" -> {
                val pc = PairedPc(pairingId, code.fingerprint, r.optString("pc_name", code.pcName), r.optString("user", code.user),
                    code.hosts, code.port, r.getString("device_id"), proximity = true)
                val store = Store(ctx)
                store.save(pc)
                store.setProximitySecret(pairingId, proximitySecret)
                pc
            }
            "confirm", "waiting" -> null
            else -> {
                Keys.delete(pairingId)
                throw IllegalStateException(if (r.optString("state") == "expired") "the code expired" else "pairing was cancelled on the computer")
            }
        }
    }

    fun abandon() = Keys.delete(pairingId)
}
