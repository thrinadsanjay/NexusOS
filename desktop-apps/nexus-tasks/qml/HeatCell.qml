import QtQuick
import NexusSoftware

// A number cell tinted by how busy it is (0..1), so heavy users stand out at a glance.
Rectangle {
    id: cell
    property string text
    property real heat: 0
    color: heat > 0.02 ? Qt.rgba(Theme.c.warning.r, Theme.c.warning.g, Theme.c.warning.b, 0.08 + Math.min(1, heat) * 0.42) : "transparent"
    Text {
        anchors.right: parent.right; anchors.rightMargin: 10
        anchors.verticalCenter: parent.verticalCenter
        text: cell.text
        color: Theme.c.text
        font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
        font.features: { "tnum": 1 }
    }
}
