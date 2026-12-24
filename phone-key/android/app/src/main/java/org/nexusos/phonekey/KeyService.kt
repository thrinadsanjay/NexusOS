package org.nexusos.phonekey

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.bluetooth.BluetoothManager
import android.bluetooth.le.AdvertiseCallback
import android.bluetooth.le.AdvertiseData
import android.bluetooth.le.AdvertiseSettings
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Handler
import android.os.HandlerThread
import android.os.IBinder
import android.os.ParcelUuid
import java.util.UUID

/**
 * Keeps Phone Key ready while the switch in the app is on:
 *  - asks each paired computer for sign-in requests every few seconds (signed with the device
 *    key) and shows a notification that opens [ApproveActivity];
 *  - advertises the rotating Bluetooth identifier for computers that use proximity. The
 *    identifier changes every 30 seconds and can't be linked to this phone without the
 *    pairing's secret; it only lets the computer wake its screen.
 */
class KeyService : Service() {
    private val thread = HandlerThread("phone-key").apply { start() }
    private val handler = Handler(thread.looper)
    private val notified = mutableSetOf<String>()
    private var advertising: AdvertiseCallback? = null
    private var window = -1L
    private var nextPc = 0

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel("ready", "Ready for sign-in", NotificationManager.IMPORTANCE_MIN))
        nm.createNotificationChannel(NotificationChannel("requests", "Sign-in requests", NotificationManager.IMPORTANCE_HIGH))
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val n = Notification.Builder(this, "ready")
            .setSmallIcon(R.drawable.ic_key)
            .setContentTitle("Phone Key is ready")
            .setContentIntent(open)
            .build()
        startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE)
        handler.post(::tick)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int) = START_STICKY

    override fun onDestroy() {
        handler.removeCallbacksAndMessages(null)
        stopAdvertising()
        thread.quitSafely()
        super.onDestroy()
    }

    private fun tick() {
        val store = Store(this)
        if (!store.serviceOn) { stopSelf(); return }
        val pcs = store.all()
        for (pc in pcs) {
            try {
                val st = Client.forPc(pc).signed(pc, "GET", "/v1/status")
                val pending = st.optJSONArray("pending") ?: continue
                for (i in 0 until pending.length()) {
                    val ch = pending.getJSONObject(i)
                    if (notified.add(ch.getString("id"))) notify(pc, ch)
                }
            } catch (_: Exception) {
                // not on the same network right now; try again next round
            }
        }
        if (notified.size > 200) notified.clear()
        advertise(pcs.filter { it.proximity })
        handler.postDelayed(::tick, 3000)
    }

    private fun notify(pc: PairedPc, ch: org.json.JSONObject) {
        val intent = Intent(this, ApproveActivity::class.java)
            .putExtra(ApproveActivity.PAIRING, pc.pairingId)
            .putExtra(ApproveActivity.CHALLENGE, ch.toString())
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        val pi = PendingIntent.getActivity(this, ch.getString("id").hashCode(), intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val n = Notification.Builder(this, "requests")
            .setSmallIcon(R.drawable.ic_key)
            .setContentTitle(Ui.sessionLabel(ch.optString("session")))
            .setContentText("${pc.user} on ${pc.pcName}")
            .setCategory(Notification.CATEGORY_CALL)
            .setContentIntent(pi)
            .setFullScreenIntent(pi, true)
            .setAutoCancel(true)
            .setTimeoutAfter(60_000)
            .build()
        if (Ui.granted(this, Manifest.permission.POST_NOTIFICATIONS)) {
            getSystemService(NotificationManager::class.java).notify(ch.getString("id").hashCode(), n)
        }
    }

    // ------------------------------------------------------------ Bluetooth proximity
    private fun advertise(pcs: List<PairedPc>) {
        if (pcs.isEmpty() || !Ui.granted(this, Manifest.permission.BLUETOOTH_ADVERTISE)) {
            stopAdvertising()
            return
        }
        val now = System.currentTimeMillis() / 1000 / Protocol.PROXIMITY_WINDOW
        if (now == window && advertising != null) return
        window = now
        // One identifier at a time; with several computers they take turns each window.
        val pc = pcs[(nextPc++) % pcs.size]
        val secret = Store(this).proximitySecret(pc.pairingId) ?: return
        val advertiser = getSystemService(BluetoothManager::class.java)?.adapter?.bluetoothLeAdvertiser ?: return
        stopAdvertising()
        val uuid = ParcelUuid(UUID.fromString(Protocol.PROXIMITY_UUID))
        val settings = AdvertiseSettings.Builder()
            .setAdvertiseMode(AdvertiseSettings.ADVERTISE_MODE_LOW_POWER)
            .setTxPowerLevel(AdvertiseSettings.ADVERTISE_TX_POWER_LOW)
            .setConnectable(false)
            .build()
        // Advertisement: the service UUID (18 bytes). Scan response: UUID + 12-byte token (30 bytes).
        val data = AdvertiseData.Builder().addServiceUuid(uuid).setIncludeDeviceName(false).build()
        val response = AdvertiseData.Builder()
            .addServiceData(uuid, Protocol.proximityToken(secret, now))
            .setIncludeDeviceName(false)
            .build()
        val cb = object : AdvertiseCallback() {}
        try {
            advertiser.startAdvertising(settings, data, response, cb)
            advertising = cb
        } catch (_: SecurityException) {
            advertising = null
        }
    }

    private fun stopAdvertising() {
        val cb = advertising ?: return
        advertising = null
        try {
            getSystemService(BluetoothManager::class.java)?.adapter?.bluetoothLeAdvertiser?.stopAdvertising(cb)
        } catch (_: SecurityException) {
        }
    }
}
