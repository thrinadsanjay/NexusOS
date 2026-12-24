package org.nexusos.phonekey

import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView

/** Small view helpers: the app builds its few screens in code (no extra UI libraries). */
object Ui {
    const val ACCENT = 0xFF31C6BD.toInt()
    const val SURFACE = 0xFF142328.toInt()
    const val BACKGROUND = 0xFF0B171B.toInt()
    const val TEXT = 0xFFE8F1F2.toInt()
    const val MUTED = 0xFF9EB3B7.toInt()
    const val NEGATIVE = 0xFFD9574F.toInt()
    const val POSITIVE = 0xFF3DBE7A.toInt()

    fun dp(ctx: Context, v: Int) = (v * ctx.resources.displayMetrics.density).toInt()

    fun column(ctx: Context, pad: Int = 20) = LinearLayout(ctx).apply {
        orientation = LinearLayout.VERTICAL
        setPadding(dp(ctx, pad), dp(ctx, pad), dp(ctx, pad), dp(ctx, pad))
    }

    fun row(ctx: Context) = LinearLayout(ctx).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }

    fun text(ctx: Context, s: String, size: Float = 15f, color: Int = TEXT, bold: Boolean = false) = TextView(ctx).apply {
        text = s
        textSize = size
        setTextColor(color)
        if (bold) typeface = Typeface.DEFAULT_BOLD
        setPadding(0, dp(ctx, 4), 0, dp(ctx, 4))
    }

    fun button(ctx: Context, label: String, primary: Boolean = false, danger: Boolean = false, onClick: () -> Unit) = Button(ctx).apply {
        text = label
        isAllCaps = false
        setTextColor(if (primary) BACKGROUND else if (danger) NEGATIVE else TEXT)
        background = GradientDrawable().apply {
            cornerRadius = dp(ctx, 10).toFloat()
            setColor(if (primary) ACCENT else Color.TRANSPARENT)
            if (!primary) setStroke(dp(ctx, 1), if (danger) NEGATIVE else 0xFF29434A.toInt())
        }
        setOnClickListener { onClick() }
    }

    fun card(ctx: Context) = column(ctx, 16).apply {
        background = GradientDrawable().apply { cornerRadius = dp(ctx, 14).toFloat(); setColor(SURFACE) }
        layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT)
            .apply { bottomMargin = dp(ctx, 12) }
    }

    fun gap(ctx: Context, h: Int = 12) = View(ctx).apply { layoutParams = LinearLayout.LayoutParams(1, dp(ctx, h)) }

    fun sessionLabel(session: String) = when (session) {
        "lock" -> "Unlock the screen"
        "login" -> "Sign in"
        "remote" -> "Unlock remotely"
        else -> session
    }

    /** Runtime permissions that only exist from a later Android version count as granted before it. */
    @android.annotation.SuppressLint("InlinedApi") // permission names are plain strings; versions checked below
    fun granted(ctx: android.content.Context, permission: String): Boolean {
        val since = mapOf(
            android.Manifest.permission.BLUETOOTH_ADVERTISE to android.os.Build.VERSION_CODES.S,
            android.Manifest.permission.POST_NOTIFICATIONS to android.os.Build.VERSION_CODES.TIRAMISU,
        )[permission] ?: 0
        return android.os.Build.VERSION.SDK_INT < since ||
            ctx.checkSelfPermission(permission) == android.content.pm.PackageManager.PERMISSION_GRANTED
    }
}
