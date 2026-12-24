package org.nexusos.phonekey

import android.app.Activity
import android.app.NotificationManager
import android.os.Bundle
import android.view.WindowManager
import org.json.JSONObject
import java.util.concurrent.Executors

/**
 * One sign-in request: what, where and as whom, then Approve (fingerprint/face/PIN, then the
 * approval key signs exactly this challenge) or Deny. Nothing is signed for a request that is
 * not for this phone's pairing (see [Protocol.checkChallenge]).
 */
class ApproveActivity : Activity() {
    companion object {
        const val PAIRING = "pairing"
        const val CHALLENGE = "challenge"
    }

    private val io = Executors.newSingleThreadExecutor()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setShowWhenLocked(true)
        setTurnScreenOn(true)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        val root = Ui.column(this, 28).apply { setBackgroundColor(Ui.BACKGROUND) }
        setContentView(root)

        val pc = Store(this).get(intent.getStringExtra(PAIRING).orEmpty())
        val challenge = try {
            pc?.let { Protocol.checkChallenge(JSONObject(intent.getStringExtra(CHALLENGE).orEmpty()), it, System.currentTimeMillis() / 1000.0) }
        } catch (e: Exception) {
            root.addView(Ui.text(this, "This request can't be approved", 20f, bold = true))
            root.addView(Ui.text(this, e.message ?: "", 15f, Ui.MUTED))
            root.addView(Ui.button(this, "Close") { finish() })
            return
        }
        if (pc == null || challenge == null) { finish(); return }
        getSystemService(NotificationManager::class.java).cancel(challenge.id.hashCode())

        root.addView(Ui.text(this, Ui.sessionLabel(challenge.session), 24f, bold = true))
        root.addView(Ui.text(this, "${challenge.user} on ${challenge.pcName}", 18f))
        root.addView(Ui.text(this, "Only approve if you are at this computer" + if (challenge.session == "remote") " or meant to unlock it." else ".", 14f, Ui.MUTED))
        root.addView(Ui.gap(this, 24))
        val status = Ui.text(this, "", 14f, Ui.MUTED)
        root.addView(Ui.button(this, "Approve", primary = true) {
            Approval.sign(this, Ui.sessionLabel(challenge.session), "${challenge.user} on ${challenge.pcName}",
                Keys.approvalSignature(pc.pairingId), challenge.payload,
                onSigned = { sig -> send(pc, "/v1/approve", JSONObject().put("challenge", challenge.id).put("signature", sig), status, "Approved") },
                onError = { msg -> status.text = msg })
        })
        root.addView(Ui.gap(this, 8))
        root.addView(Ui.button(this, "Deny", danger = true) {
            send(pc, "/v1/deny", JSONObject().put("challenge", challenge.id), status, "Denied")
        })
        root.addView(status)
    }

    private fun send(pc: PairedPc, path: String, body: JSONObject, status: android.widget.TextView, done: String) {
        status.text = "Sending…"
        io.execute {
            val msg = try { Client.forPc(pc).signed(pc, "POST", path, body); null } catch (e: Exception) { e.message ?: "failed" }
            runOnUiThread {
                if (msg == null) { status.setTextColor(Ui.POSITIVE); status.text = done; status.postDelayed({ finish() }, 800) }
                else { status.setTextColor(Ui.NEGATIVE); status.text = msg }
            }
        }
    }
}
