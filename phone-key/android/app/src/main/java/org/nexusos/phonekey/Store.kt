package org.nexusos.phonekey

import android.content.Context
import org.json.JSONArray

/** Paired computers (no private keys: those stay in the Keystore). App-private storage, no backup. */
class Store(private val ctx: Context) {
    private val prefs = ctx.getSharedPreferences("paired", Context.MODE_PRIVATE)

    fun all(): List<PairedPc> {
        val a = JSONArray(prefs.getString("pcs", "[]"))
        return (0 until a.length()).map { PairedPc.fromJson(a.getJSONObject(it)) }
    }

    fun get(pairingId: String) = all().firstOrNull { it.pairingId == pairingId }

    @Synchronized
    fun save(pc: PairedPc) {
        val list = all().filter { it.pairingId != pc.pairingId } + pc
        prefs.edit().putString("pcs", JSONArray(list.map { it.toJson() }).toString()).apply()
    }

    @Synchronized
    fun remove(pairingId: String) {
        prefs.edit()
            .putString("pcs", JSONArray(all().filter { it.pairingId != pairingId }.map { it.toJson() }).toString())
            .remove("prox.$pairingId")
            .apply()
        Keys.delete(pairingId)
    }

    fun setProximitySecret(pairingId: String, secret: ByteArray) =
        prefs.edit().putString("prox.$pairingId", Keys.seal(secret, "proximity:$pairingId")).apply()

    fun proximitySecret(pairingId: String): ByteArray? =
        prefs.getString("prox.$pairingId", null)?.let { runCatching { Keys.open(it, "proximity:$pairingId") }.getOrNull() }

    var serviceOn: Boolean
        get() = prefs.getBoolean("service", false)
        set(v) = prefs.edit().putBoolean("service", v).apply()
}
