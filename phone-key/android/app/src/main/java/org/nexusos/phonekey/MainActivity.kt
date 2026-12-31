package org.nexusos.phonekey

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.ClipboardManager
import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Switch
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning
import org.json.JSONObject
import java.util.concurrent.Executors

/**
 * Paired computers with their state, Unlock (remote unlock), pairing, and the switch that keeps
 * Phone Key ready in the background (notifications for sign-in requests, Bluetooth proximity).
 */
class MainActivity : Activity() {
    private val io = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    private lateinit var store: Store
    private lateinit var list: LinearLayout
    private val states = mutableMapOf<String, JSONObject?>()
    private val errors = mutableMapOf<String, String>()
    private var visible = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = Store(this)
        val root = Ui.column(this)
        root.addView(Ui.text(this, "Nexus Phone Key", 24f, bold = true))
        root.addView(Ui.text(this, "Sign in to your NexusOS computers with your fingerprint or PIN.", 14f, Ui.MUTED))
        root.addView(Ui.gap(this))
        list = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        root.addView(list)
        root.addView(Ui.button(this, "Pair with a computer", primary = true) { scan() })
        root.addView(Ui.gap(this))
        root.addView(Switch(this).apply {
            text = "Ready for sign-in requests"
            setTextColor(Ui.TEXT)
            isChecked = store.serviceOn
            setOnCheckedChangeListener { _, on -> setService(on) }
        })
        root.addView(Ui.text(this, "Shows a notification when a computer asks, and lets paired computers notice this phone nearby over Bluetooth (wake only, never unlock).", 12f, Ui.MUTED))
        setContentView(ScrollView(this).apply { setBackgroundColor(Ui.BACKGROUND); addView(root) })
        askPermissions()
    }

    override fun onResume() {
        super.onResume()
        visible = true
        poll()
    }

    override fun onPause() {
        visible = false
        super.onPause()
    }

    @android.annotation.SuppressLint("InlinedApi") // Ui.granted() skips permissions the Android version lacks
    private fun askPermissions() {
        val wanted = listOf(Manifest.permission.POST_NOTIFICATIONS, Manifest.permission.BLUETOOTH_ADVERTISE)
            .filter { !Ui.granted(this, it) }
        if (wanted.isNotEmpty()) requestPermissions(wanted.toTypedArray(), 1)
    }

    private fun setService(on: Boolean) {
        store.serviceOn = on
        val i = Intent(this, KeyService::class.java)
        if (on) startForegroundService(i) else stopService(i)
    }

    // ------------------------------------------------------------ list
    private fun poll() {
        if (!visible) return
        val pcs = store.all()
        io.execute {
            for (pc in pcs) {
                try {
                    states[pc.pairingId] = Client.forPc(pc).signed(pc, "GET", "/v1/status")
                    errors.remove(pc.pairingId)
                } catch (e: Client.Refused) {
                    states[pc.pairingId] = null
                    errors[pc.pairingId] = e.message ?: "refused"
                } catch (e: Exception) {
                    states[pc.pairingId] = null
                    errors[pc.pairingId] = "not reachable"
                }
            }
            main.post { render(pcs) }
        }
        main.postDelayed({ poll() }, 3000)
    }

    private fun render(pcs: List<PairedPc>) {
        list.removeAllViews()
        if (pcs.isEmpty()) list.addView(Ui.text(this, "No computers yet. In NexusOS open Command Center → Users & Sign-in → Add phone, then tap Pair.", 14f, Ui.MUTED))
        for (pc in pcs) {
            val st = states[pc.pairingId]
            val card = Ui.card(this)
            card.addView(Ui.text(this, "${pc.user} on ${pc.pcName}", 17f, bold = true))
            val line = when {
                st != null -> (if (st.optBoolean("locked")) "Locked" else "Unlocked") + (if (st.optBoolean("phone_key")) "" else " · Phone Key off for this account")
                else -> errors[pc.pairingId] ?: "Checking…"
            }
            card.addView(Ui.text(this, line, 14f, if (st == null) Ui.MUTED else Ui.TEXT))
            val pending = st?.optJSONArray("pending")
            for (i in 0 until (pending?.length() ?: 0)) {
                val ch = pending!!.getJSONObject(i)
                card.addView(Ui.button(this, "Approve: ${Ui.sessionLabel(ch.optString("session"))}", primary = true) { approve(pc, ch) })
            }
            val buttons = Ui.row(this)
            if (st != null && st.optBoolean("remote_unlock") && st.optBoolean("locked")) {
                buttons.addView(Ui.button(this, "Unlock", primary = true) { unlock(pc) })
            }
            if (CameraService.running == pc.pairingId) {
                card.addView(Ui.text(this, "Camera: ${CameraService.status}", 14f, Ui.POSITIVE))
                buttons.addView(Ui.button(this, "Stop camera", primary = true) { CameraService.stop(this); main.postDelayed({ render(store.all()) }, 300) })
            } else if (st != null && st.optBoolean("camera") && CameraService.running == null) {
                buttons.addView(Ui.button(this, "Use as camera") { useAsCamera(pc) })
            }
            if (CameraService.running == null && CameraService.lastError.isNotEmpty() && cameraTried == pc.pairingId) {
                card.addView(Ui.text(this, "Camera: ${CameraService.lastError}", 13f, Ui.NEGATIVE))
            }
            buttons.addView(Ui.button(this, "Remove", danger = true) { remove(pc) })
            card.addView(buttons)
            list.addView(card)
        }
    }

    // ------------------------------------------------------------ phone camera
    private var cameraTried: String? = null

    private fun useAsCamera(pc: PairedPc) {
        if (!Ui.granted(this, Manifest.permission.CAMERA)) {
            requestPermissions(arrayOf(Manifest.permission.CAMERA), 2)
            return
        }
        AlertDialog.Builder(this)
            .setTitle("Camera for ${pc.pcName}")
            .setMessage("Every app on ${pc.pcName} can use this phone's camera until you tap Stop. Nothing is recorded.")
            .setPositiveButton("Back camera") { _, _ -> startCamera(pc, front = false) }
            .setNeutralButton("Front camera") { _, _ -> startCamera(pc, front = true) }
            .setNegativeButton("Cancel", null)
            .show()
    }

    private fun startCamera(pc: PairedPc, front: Boolean) {
        cameraTried = pc.pairingId
        CameraService.start(this, pc.pairingId, front)
        main.postDelayed({ render(store.all()) }, 300)
    }

    private fun approve(pc: PairedPc, challenge: JSONObject) {
        startActivity(Intent(this, ApproveActivity::class.java)
            .putExtra(ApproveActivity.PAIRING, pc.pairingId).putExtra(ApproveActivity.CHALLENGE, challenge.toString()))
    }

    private fun unlock(pc: PairedPc) {
        io.execute {
            try {
                val ch = Client.forPc(pc).signed(pc, "POST", "/v1/unlock", JSONObject())
                main.post { approve(pc, ch) }
            } catch (e: Exception) {
                main.post { alert("Couldn't unlock", e.message ?: "error") }
            }
        }
    }

    private fun remove(pc: PairedPc) {
        AlertDialog.Builder(this)
            .setTitle("Remove ${pc.pcName}?")
            .setMessage("Deletes this phone's keys for ${pc.user}. Also revoke the phone on the computer (Command Center → Users & Sign-in).")
            .setPositiveButton("Remove") { _, _ -> store.remove(pc.pairingId); render(store.all()) }
            .setNegativeButton("Cancel", null)
            .show()
    }

    // ------------------------------------------------------------ pairing
    private fun scan() {
        GmsBarcodeScanning.getClient(this).startScan()
            .addOnSuccessListener { barcode -> barcode.rawValue?.let { startPairing(it) } }
            .addOnFailureListener { pasteInstead() }
    }

    /** Without Google Play services: paste the pairing code (Command Center → Add phone → Copy code). */
    private fun pasteInstead() {
        val field = EditText(this).apply {
            hint = "nexusos-phonekey:…"
            setText((getSystemService(CLIPBOARD_SERVICE) as ClipboardManager).primaryClip?.getItemAt(0)?.coerceToText(this@MainActivity)?.toString().orEmpty())
        }
        AlertDialog.Builder(this).setTitle("Pairing code").setView(field)
            .setPositiveButton("Pair") { _, _ -> startPairing(field.text.toString().trim()) }
            .setNegativeButton("Cancel", null).show()
    }

    private fun startPairing(text: String) {
        val code = Protocol.parseQr(text, System.currentTimeMillis() / 1000)
            ?: return alert("Not a pairing code", "Scan the code shown in Command Center → Users & Sign-in → Add phone. It is valid for 5 minutes.")
        AlertDialog.Builder(this)
            .setTitle("Pair with ${code.pcName}?")
            .setMessage("This phone will sign in as ${code.user} on ${code.pcName}, and only as ${code.user}.")
            .setPositiveButton("Continue") { _, _ -> pair(Pairing(this, code)) }
            .setNegativeButton("Cancel", null)
            .show()
    }

    private fun pair(p: Pairing) {
        io.execute {
            val data = try { p.prepare() } catch (e: Exception) { main.post { alert("Couldn't create keys", e.message ?: "") }; return@execute }
            main.post {
                Approval.sign(this, "Pair with ${p.code.pcName}", "Confirm it's you to create the sign-in key",
                    Keys.approvalSignature(p.pairingId), data,
                    onSigned = { sig -> sendPairing(p, sig) },
                    onError = { msg -> p.abandon(); alert("Pairing cancelled", msg) })
            }
        }
    }

    private fun sendPairing(p: Pairing, approvalSig: String) {
        io.execute {
            val code = try { p.send(approvalSig) } catch (e: Exception) { main.post { alert("Pairing failed", e.message ?: "") }; return@execute }
            main.post {
                val dialog = AlertDialog.Builder(this)
                    .setTitle(code.substring(0, 3) + " " + code.substring(3))
                    .setMessage("Check that ${p.code.pcName} shows the same code, then confirm there.")
                    .setNegativeButton("Cancel") { _, _ -> p.abandon() }
                    .setCancelable(false)
                    .show()
                waitForConfirm(p, dialog)
            }
        }
    }

    private fun waitForConfirm(p: Pairing, dialog: AlertDialog) {
        io.execute {
            val result = try { p.poll() } catch (e: Exception) { main.post { dialog.dismiss(); alert("Pairing ended", e.message ?: "") }; return@execute }
            main.post {
                if (!dialog.isShowing) return@post
                if (result == null) {
                    main.postDelayed({ waitForConfirm(p, dialog) }, 1500)
                } else {
                    dialog.dismiss()
                    alert("Paired", "${result.pcName} now accepts this phone for ${result.user}.")
                    render(store.all())
                    if (store.serviceOn) startForegroundService(Intent(this, KeyService::class.java))
                }
            }
        }
    }

    private fun alert(title: String, message: String) {
        AlertDialog.Builder(this).setTitle(title).setMessage(message).setPositiveButton("OK", null).show()
    }
}
