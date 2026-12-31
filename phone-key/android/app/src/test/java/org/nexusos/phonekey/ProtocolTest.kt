package org.nexusos.phonekey

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Test
import java.security.KeyPairGenerator
import java.security.Signature
import java.security.spec.ECGenParameterSpec

/** The app's protocol code against vectors produced by nexus-authd itself (phone-key/tools/make_vectors.py). */
class ProtocolTest {
    private val v = JSONObject(javaClass.classLoader!!.getResource("vectors.json")!!.readText())
    private val secret = Protocol.b64d(v.getString("secret"))

    private fun offer(): Map<String, Any?> {
        val o = v.getJSONObject("offer")
        val features = o.getJSONArray("features").let { a -> (0 until a.length()).map { a.getString(it) } }
        return mapOf(
            "name" to o.getString("name"), "platform" to o.getString("platform"),
            "device_key" to o.getString("device_key"), "approval_key" to o.getString("approval_key"),
            "proximity_secret" to o.getString("proximity_secret"), "features" to features,
        )
    }

    @Test
    fun pairingTranscriptProofAndCodeMatchTheComputer() {
        val data = Protocol.transcript("sess-123", v.getString("pc_id"), offer())
        assertEquals(v.getString("transcript"), Protocol.b64e(data))
        assertEquals(v.getString("proof"), Protocol.proof(secret, data))
        assertEquals(v.getString("confirm_code"), Protocol.confirmCode(secret, data))
        assertEquals(v.getString("status_proof"), Protocol.statusProof(secret, "sess-123"))
    }

    @Test
    fun signedRequestMessageMatches() {
        val r = v.getJSONObject("request")
        val msg = Protocol.requestMessage(
            r.getString("method"), r.getString("path"), r.getString("device"), r.getString("ts"), r.getString("nonce"),
            r.getString("body").toByteArray(),
        )
        assertEquals(r.getString("message"), Protocol.b64e(msg))
        assertEquals("1766570000.125", Protocol.timestamp(1766570000125L))
        val n = Protocol.nonce()
        assert(n.length in 16..64)
    }

    @Test
    fun proximityTokenMatches() {
        val p = v.getJSONObject("proximity")
        assertEquals(p.getString("token"), Protocol.hex(Protocol.proximityToken(secret, p.getLong("window"))))
    }

    @Test
    fun qrCodeIsParsedAndCheckedForExpiry() {
        val code = Protocol.parseQr(v.getString("qr"), 1766570000L)
        assertNotNull(code)
        assertEquals("alice", code!!.user)
        assertEquals(listOf("192.168.1.10"), code.hosts)
        assertEquals(47820, code.port)
        assertNull(Protocol.parseQr(v.getString("qr"), 1766570301L)) // expired
        assertNull(Protocol.parseQr("https://example.com", 0))
    }

    private fun pc(user: String = "alice", device: String = "dev-1", fp: String = v.getString("pc_id")) =
        PairedPc("p1", fp, "nexus-desk", user, listOf("192.168.1.10"), 47820, device, false)

    @Test
    fun challengeIsCheckedBeforeSigning() {
        val ch = v.getJSONObject("challenge")
        val c = Protocol.checkChallenge(ch, pc(), 1766570001.0)
        assertEquals("lock", c.session)
        // another account, another phone, another computer, expired: never signed
        assertThrows(IllegalArgumentException::class.java) { Protocol.checkChallenge(ch, pc(user = "bob"), 1766570001.0) }
        assertThrows(IllegalArgumentException::class.java) { Protocol.checkChallenge(ch, pc(device = "dev-2"), 1766570001.0) }
        assertThrows(IllegalArgumentException::class.java) { Protocol.checkChallenge(ch, pc(fp = "cd".repeat(32)), 1766570001.0) }
        assertThrows(IllegalArgumentException::class.java) { Protocol.checkChallenge(ch, pc(), 1766570061.0) }
        // the id shown must be the id signed
        val swapped = JSONObject(ch.toString()).put("id", "other")
        assertThrows(IllegalArgumentException::class.java) { Protocol.checkChallenge(swapped, pc(), 1766570001.0) }
    }

    @Test
    fun ecdsaSignaturesAreDerP256() {
        val kp = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        val sig = Signature.getInstance("SHA256withECDSA").run { initSign(kp.private); update(byteArrayOf(1)); sign() }
        assertEquals(0x30, sig[0].toInt() and 0xff) // DER SEQUENCE, as authd's cryptography verify expects
        assertEquals(91, kp.public.encoded.size) // X.509 SubjectPublicKeyInfo for P-256
    }

    @Test
    fun cameraHelloAndFrames() {
        val hello = String(Protocol.cameraHello("tok", 90, false))
        assertEquals('\n', hello.last())
        val json = JSONObject(hello.trim())
        assertEquals("tok", json.getString("token"))
        assertEquals(90, json.getInt("rotation"))
        assertEquals(false, json.getBoolean("mirror"))
        assertEquals(listOf(0, 1, 2, 3), Protocol.frameHeader(0x00010203).map { it.toInt() })
        assertEquals(listOf(0, 0, 0, 0), Protocol.frameHeader(0).map { it.toInt() })
        assertThrows(IllegalArgumentException::class.java) { Protocol.frameHeader(Protocol.MAX_FRAME + 1) }
    }

    @Test
    fun cameraRotationKeepsPicturesUpright() {
        // typical phones: back sensor mounted at 90°, front at 270°
        assertEquals(90, Protocol.cameraRotation(90, 0, front = false)) // portrait
        assertEquals(0, Protocol.cameraRotation(90, 90, front = false)) // landscape, top to the left
        assertEquals(180, Protocol.cameraRotation(90, 270, front = false))
        assertEquals(270, Protocol.cameraRotation(270, 0, front = true))
        assertEquals(0, Protocol.cameraRotation(270, 90, front = true))
    }

    @Test
    fun nv21FromPaddedSemiPlanarPlanes() {
        // 4x2 picture, Y rows padded to 6; U/V interleaved (pixel stride 2) as most phones deliver
        val y = byteArrayOf(1, 2, 3, 4, 0, 0, 5, 6, 7, 8, 0, 0)
        val u = byteArrayOf(10, 20, 11, 21)
        val v = byteArrayOf(20, 11, 21, 0)
        val out = Protocol.nv21(4, 2, y, 6, u, v, 4, 2)
        assertEquals(listOf(1, 2, 3, 4, 5, 6, 7, 8, 20, 10, 21, 11), out.map { it.toInt() })
        // planar chroma (pixel stride 1)
        val planar = Protocol.nv21(4, 2, y, 6, byteArrayOf(10, 11), byteArrayOf(20, 21), 2, 1)
        assertEquals(listOf(1, 2, 3, 4, 5, 6, 7, 8, 20, 10, 21, 11), planar.map { it.toInt() })
    }
}
