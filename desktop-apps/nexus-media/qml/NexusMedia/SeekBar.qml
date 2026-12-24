import QtQuick

// Seek bar: progress, cached range, chapter ticks, A-B loop range and a hover preview
// (frame from the preview strip, time and chapter name). Drag or click to seek.
Item {
    id: bar
    property real position: 0
    property real duration: 0
    property real cached: 0
    property var chapters: []
    property real loopA: -1
    property real loopB: -1
    property string previewImage: ""
    property int previewCount: 0
    property bool osd: true
    property bool showPreview: true
    signal seek(real seconds)
    readonly property bool active: ma.containsMouse || ma.pressed
    readonly property real shown: ma.pressed ? dragPos : position
    property real dragPos: 0
    implicitHeight: 22

    function frac(t) { return duration > 0 ? Math.max(0, Math.min(1, t / duration)) : 0 }
    function timeAt(x) { return duration * Math.max(0, Math.min(1, x / track.width)) }
    function fmt(s) {
        s = Math.max(0, Math.floor(s))
        const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), sec = s % 60
        return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(sec).padStart(2, "0")
    }
    function chapterAt(t) {
        let name = ""
        for (let i = 0; i < chapters.length; i++) if (chapters[i].time <= t) name = chapters[i].title
        return name
    }

    Rectangle {
        id: track
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width
        height: bar.active ? 7 : 5
        radius: height / 2
        color: bar.osd ? Qt.rgba(1, 1, 1, 0.22) : Theme.c.border
        Behavior on height { NumberAnimation { duration: 90 } }
        Rectangle { // cached ahead
            height: parent.height; radius: parent.radius
            width: parent.width * bar.frac(Math.max(bar.position, bar.cached))
            color: bar.osd ? Qt.rgba(1, 1, 1, 0.33) : Theme.c.surfaceElevated
        }
        Rectangle { // A-B loop
            visible: bar.loopA >= 0
            x: parent.width * bar.frac(bar.loopA)
            width: bar.loopB >= 0 ? parent.width * (bar.frac(bar.loopB) - bar.frac(bar.loopA)) : 3
            height: parent.height + 6; y: -3; radius: 3
            color: Qt.rgba(0.77, 0.47, 0.31, 0.55)
        }
        Rectangle {
            height: parent.height; radius: parent.radius
            width: parent.width * bar.frac(bar.shown)
            color: Theme.c.accent
        }
        Repeater { // chapter gaps
            model: bar.chapters
            delegate: Rectangle {
                required property var modelData
                visible: modelData.time > 0
                x: track.width * bar.frac(modelData.time) - 1
                width: 2; height: track.height
                color: bar.osd ? "#03080A" : Theme.c.background
            }
        }
        Rectangle {
            width: bar.active ? 15 : 0; height: width; radius: width / 2
            anchors.verticalCenter: parent.verticalCenter
            x: parent.width * bar.frac(bar.shown) - width / 2
            color: "#FFFFFF"
            Behavior on width { NumberAnimation { duration: 90 } }
        }
    }

    MouseArea {
        id: ma
        anchors.fill: parent
        anchors.topMargin: -8; anchors.bottomMargin: -8
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        enabled: bar.duration > 0
        onPressed: mouse => { bar.dragPos = bar.timeAt(mouse.x) }
        onPositionChanged: mouse => { if (pressed) bar.dragPos = bar.timeAt(mouse.x) }
        onReleased: bar.seek(bar.dragPos)
        onWheel: wheel => bar.seek(bar.position + (wheel.angleDelta.y > 0 ? 5 : -5))
    }

    // hover preview
    Image { id: strip; visible: false; source: bar.previewImage; asynchronous: true }
    Item {
        id: tip
        visible: bar.showPreview && ma.containsMouse && bar.duration > 0
        readonly property real t: bar.timeAt(ma.mouseX)
        readonly property bool hasFrame: bar.previewCount > 0 && strip.status === Image.Ready
        width: hasFrame ? 200 : label.implicitWidth + 16
        height: (hasFrame ? 112 : 0) + 26
        x: Math.max(0, Math.min(bar.width - width, ma.mouseX - width / 2))
        y: -height - 16
        Rectangle {
            anchors.fill: parent
            radius: 10
            color: "#0B171B"
            border.color: tip.hasFrame ? Qt.rgba(1, 1, 1, 0.8) : Theme.c.border
            border.width: tip.hasFrame ? 2 : 1
            clip: true
            Image {
                visible: tip.hasFrame
                x: 2; y: 2; width: parent.width - 4; height: 110
                source: bar.previewImage
                readonly property real fw: strip.sourceSize.width / Math.max(1, bar.previewCount)
                sourceClipRect: Qt.rect(Math.min(bar.previewCount - 1, Math.floor(tip.t / bar.duration * bar.previewCount)) * fw, 0, fw, strip.sourceSize.height)
                fillMode: Image.PreserveAspectCrop
            }
            Row {
                anchors.bottom: parent.bottom; anchors.bottomMargin: 5
                anchors.left: parent.left; anchors.leftMargin: 8
                anchors.right: parent.right; anchors.rightMargin: 8
                Text {
                    width: parent.width - time.width
                    text: bar.chapterAt(tip.t)
                    elide: Text.ElideRight
                    color: "#E8F1F2"; font.family: Theme.fontFamily; font.pixelSize: 12
                }
                Text { id: time; text: bar.fmt(tip.t); color: "#E8F1F2"; font.family: Theme.fontFamily; font.pixelSize: 12; font.weight: Font.DemiBold }
            }
            Text { id: label; visible: false; text: bar.chapterAt(tip.t) + "  " + bar.fmt(tip.t); font.pixelSize: 12 }
        }
    }
}
