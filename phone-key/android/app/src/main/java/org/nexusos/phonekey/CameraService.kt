package org.nexusos.phonekey

import android.Manifest
import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.graphics.ImageFormat
import android.graphics.Rect
import android.graphics.YuvImage
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.hardware.camera2.params.OutputConfiguration
import android.hardware.camera2.params.SessionConfiguration
import android.media.ImageReader
import android.os.Handler
import android.os.HandlerThread
import android.os.IBinder
import android.util.Size
import android.view.Surface
import android.view.WindowManager
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.OutputStream
import java.util.concurrent.Executor
import java.util.concurrent.atomic.AtomicReference
import javax.net.ssl.SSLSocket
import kotlin.math.abs

/**
 * This phone as the webcam of a paired NexusOS computer, while the user keeps it on:
 * a signed request to Phone Key gets a one-time token, then the pictures go as JPEGs over TLS
 * to the computer's phone camera service (the same pinned certificate). A notification with
 * Stop stays up the whole time; nothing is saved on the phone or the computer.
 */
class CameraService : Service() {
    private val thread = HandlerThread("phone-camera").apply { start() }
    private val handler = Handler(thread.looper)
    private val sender = HandlerThread("phone-camera-send").apply { start() }
    private val sendHandler = Handler(sender.looper)
    private val latest = AtomicReference<ByteArray?>(null)
    private var socket: SSLSocket? = null
    private var out: OutputStream? = null
    private var camera: CameraDevice? = null
    private var session: CameraCaptureSession? = null
    private var reader: ImageReader? = null
    @Volatile private var stopping = false

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        getSystemService(NotificationManager::class.java)
            .createNotificationChannel(NotificationChannel(CHANNEL, "Phone camera", NotificationManager.IMPORTANCE_LOW))
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopSelf()
            return START_NOT_STICKY
        }
        val pc = intent?.getStringExtra(PAIRING)?.let { Store(this).get(it) }
        if (pc == null || running != null) {
            stopSelf()
            return START_NOT_STICKY
        }
        val front = intent.getBooleanExtra(FRONT, false)
        startForeground(2, notification("Connecting to ${pc.pcName}…"), ServiceInfo.FOREGROUND_SERVICE_TYPE_CAMERA)
        running = pc.pairingId
        status = "Connecting…"
        handler.post { start(pc, front) }
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        stopping = true
        running = null
        status = ""
        handler.post { closeCamera() }
        sendHandler.post {
            runCatching { out?.write(Protocol.frameHeader(0)); out?.flush() } // tell the computer: stopped
            runCatching { socket?.close() }
        }
        thread.quitSafely()
        sender.quitSafely()
        super.onDestroy()
    }

    private fun notification(text: String): Notification {
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val stop = PendingIntent.getService(
            this, 1, Intent(this, CameraService::class.java).setAction(ACTION_STOP), PendingIntent.FLAG_IMMUTABLE,
        )
        return Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_key)
            .setContentTitle("Phone camera")
            .setContentText(text)
            .setOngoing(true)
            .setContentIntent(open)
            .addAction(Notification.Action.Builder(null, "Stop", stop).build())
            .build()
    }

    private fun update(text: String) {
        status = text
        getSystemService(NotificationManager::class.java).notify(2, notification(text))
    }

    private fun fail(message: String) {
        lastError = message
        stopSelf()
    }

    // ------------------------------------------------------------ connection
    private fun start(pc: PairedPc, front: Boolean) {
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            return fail("Allow the camera for Nexus Phone Key first")
        }
        val manager = getSystemService(CameraManager::class.java)
        val id = manager.cameraIdList.firstOrNull { id ->
            val facing = manager.getCameraCharacteristics(id).get(CameraCharacteristics.LENS_FACING)
            facing == if (front) CameraCharacteristics.LENS_FACING_FRONT else CameraCharacteristics.LENS_FACING_BACK
        } ?: return fail("This phone has no ${if (front) "front" else "back"} camera")
        val chars = manager.getCameraCharacteristics(id)
        val rotation = Protocol.cameraRotation(chars.get(CameraCharacteristics.SENSOR_ORIENTATION) ?: 90, deviceDegrees(), front)
        try {
            val client = Client.forPc(pc)
            val grant = client.signed(pc, "POST", Protocol.CAMERA_START, JSONObject())
            val s = client.socket(grant.getInt("port"))
            socket = s
            val o = s.outputStream
            o.write(Protocol.cameraHello(grant.getString("token"), rotation, false))
            o.flush()
            val reply = JSONObject(readLine(s))
            if (!reply.optBoolean("ok")) return fail(reply.optString("error", "the computer refused"))
            out = o
        } catch (e: Client.Refused) {
            return fail(e.message ?: "refused")
        } catch (e: Exception) {
            return fail("Couldn't reach ${pc.pcName}: ${e.message ?: "error"}")
        }
        if (stopping) return
        openCamera(manager, id, chars)
        update("Streaming to ${pc.pcName}")
        sendLoop()
    }

    private fun readLine(s: SSLSocket): String {
        val buf = ByteArrayOutputStream()
        val input = s.inputStream
        while (buf.size() < 1024) {
            val b = input.read()
            if (b < 0 || b == '\n'.code) break
            buf.write(b)
        }
        return buf.toString(Charsets.UTF_8.name())
    }

    @Suppress("DEPRECATION")
    private fun deviceDegrees(): Int = when (getSystemService(WindowManager::class.java).defaultDisplay.rotation) {
        Surface.ROTATION_90 -> 90
        Surface.ROTATION_180 -> 180
        Surface.ROTATION_270 -> 270
        else -> 0
    }

    /** Sends the newest picture; older ones are dropped when the network is slower than the camera. */
    private fun sendLoop() {
        sendHandler.post(object : Runnable {
            override fun run() {
                if (stopping) return
                val jpeg = latest.getAndSet(null)
                if (jpeg != null) {
                    try {
                        out?.write(Protocol.frameHeader(jpeg.size) + jpeg)
                        out?.flush()
                    } catch (e: Exception) {
                        handler.post { fail("The computer closed the camera") }
                        return
                    }
                }
                sendHandler.postDelayed(this, if (jpeg == null) 10L else 0L)
            }
        })
    }

    // ------------------------------------------------------------ camera
    @SuppressLint("MissingPermission") // checked in start()
    private fun openCamera(manager: CameraManager, id: String, chars: CameraCharacteristics) {
        val sizes = chars.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)
            ?.getOutputSizes(ImageFormat.YUV_420_888).orEmpty()
        val size = sizes.minByOrNull { abs(it.width * it.height - 1280 * 720) } ?: Size(640, 480)
        val r = ImageReader.newInstance(size.width, size.height, ImageFormat.YUV_420_888, 3)
        reader = r
        r.setOnImageAvailableListener({ ir ->
            val image = ir.acquireLatestImage() ?: return@setOnImageAvailableListener
            try {
                if (latest.get() == null) { // the previous picture has been sent
                    val p = image.planes
                    val nv21 = Protocol.nv21(
                        image.width, image.height,
                        bytes(p[0].buffer), p[0].rowStride,
                        bytes(p[1].buffer), bytes(p[2].buffer), p[1].rowStride, p[1].pixelStride,
                    )
                    val jpeg = ByteArrayOutputStream()
                    YuvImage(nv21, ImageFormat.NV21, image.width, image.height, null)
                        .compressToJpeg(Rect(0, 0, image.width, image.height), JPEG_QUALITY, jpeg)
                    if (jpeg.size() <= Protocol.MAX_FRAME) latest.set(jpeg.toByteArray())
                }
            } finally {
                image.close()
            }
        }, handler)
        manager.openCamera(id, object : CameraDevice.StateCallback() {
            override fun onOpened(device: CameraDevice) {
                if (stopping) return device.close()
                camera = device
                val request = device.createCaptureRequest(CameraDevice.TEMPLATE_RECORD).apply {
                    addTarget(r.surface)
                    set(CaptureRequest.CONTROL_MODE, CaptureRequest.CONTROL_MODE_AUTO)
                }
                val executor = Executor { handler.post(it) }
                device.createCaptureSession(SessionConfiguration(
                    SessionConfiguration.SESSION_REGULAR, listOf(OutputConfiguration(r.surface)), executor,
                    object : CameraCaptureSession.StateCallback() {
                        override fun onConfigured(s: CameraCaptureSession) {
                            session = s
                            s.setRepeatingRequest(request.build(), null, handler)
                        }

                        override fun onConfigureFailed(s: CameraCaptureSession) = fail("The camera couldn't start")
                    },
                ))
            }

            override fun onDisconnected(device: CameraDevice) = fail("Another app took the camera")
            override fun onError(device: CameraDevice, error: Int) = fail("Camera error $error")
        }, handler)
    }

    private fun bytes(buffer: java.nio.ByteBuffer): ByteArray {
        buffer.rewind()
        return ByteArray(buffer.remaining()).also { buffer.get(it) }
    }

    private fun closeCamera() {
        runCatching { session?.close() }
        runCatching { camera?.close() }
        runCatching { reader?.close() }
        session = null
        camera = null
        reader = null
    }

    companion object {
        const val PAIRING = "pairing"
        const val FRONT = "front"
        const val ACTION_STOP = "org.nexusos.phonekey.STOP_CAMERA"
        private const val CHANNEL = "camera"
        private const val JPEG_QUALITY = 70

        /** The pairing streaming now (one at a time), its state and the last error, for the app's screen. */
        @Volatile var running: String? = null
        @Volatile var status: String = ""
        @Volatile var lastError: String = ""

        fun start(ctx: Context, pairingId: String, front: Boolean) {
            lastError = ""
            ctx.startForegroundService(Intent(ctx, CameraService::class.java).putExtra(PAIRING, pairingId).putExtra(FRONT, front))
        }

        fun stop(ctx: Context) {
            ctx.startService(Intent(ctx, CameraService::class.java).setAction(ACTION_STOP))
        }
    }
}
