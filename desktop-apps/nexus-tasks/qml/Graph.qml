import QtQuick
import NexusSoftware

// A 60-second history graph: filled line for `values`, optional dashed line for `values2`.
// maxValue 0 scales to the largest value (network rates).
Rectangle {
    id: g
    property var values: []
    property var values2: []
    property real maxValue: 100
    property color lineColor: Theme.c.accent
    property bool grid: true
    property bool compact: false
    readonly property real scaleTop: {
        if (maxValue > 0) return maxValue
        let m = 0
        for (const v of values) m = Math.max(m, v)
        for (const v of values2) m = Math.max(m, v)
        return m > 0 ? m * 1.15 : 1
    }
    color: compact ? "transparent" : Theme.c.surface
    border.color: compact ? "transparent" : Qt.rgba(lineColor.r, lineColor.g, lineColor.b, 0.55)
    radius: compact ? 0 : 4
    onValuesChanged: canvas.requestPaint()
    onValues2Changed: canvas.requestPaint()
    onLineColorChanged: canvas.requestPaint()
    Canvas {
        id: canvas
        anchors.fill: parent
        anchors.margins: g.compact ? 0 : 1
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onPaint: {
            const ctx = getContext("2d")
            ctx.reset()
            const w = width, h = height
            if (g.grid && !g.compact) {
                ctx.strokeStyle = Qt.rgba(g.lineColor.r, g.lineColor.g, g.lineColor.b, 0.12)
                ctx.lineWidth = 1
                for (let i = 1; i < 10; ++i) { const y = Math.round(h * i / 10) + 0.5; ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke() }
                for (let i = 1; i < 20; ++i) { const x = Math.round(w * i / 20) + 0.5; ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke() }
            }
            function plot(vals, fill, dashed) {
                if (!vals || vals.length < 2) return
                const n = vals.length
                ctx.beginPath()
                for (let i = 0; i < n; ++i) {
                    const x = w * i / (n - 1)
                    const y = h - Math.min(1, Math.max(0, vals[i] / g.scaleTop)) * (h - 1)
                    if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y)
                }
                ctx.strokeStyle = g.lineColor
                ctx.lineWidth = g.compact ? 1.2 : 1.6
                if (ctx.setLineDash) ctx.setLineDash(dashed ? [4, 3] : [])
                ctx.stroke()
                if (fill) {
                    ctx.lineTo(w, h); ctx.lineTo(0, h); ctx.closePath()
                    ctx.fillStyle = Qt.rgba(g.lineColor.r, g.lineColor.g, g.lineColor.b, 0.18)
                    ctx.fill()
                }
            }
            plot(g.values, true, false)
            plot(g.values2, false, true)
        }
    }
}
