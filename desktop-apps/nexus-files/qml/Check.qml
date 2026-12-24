import QtQuick
import QtQuick.Controls.Basic as B
import NexusSoftware

B.CheckBox {
    id: c
    spacing: 8
    indicator: Rectangle {
        implicitWidth: 18; implicitHeight: 18
        x: c.leftPadding; y: (c.height - height) / 2
        radius: 5
        color: c.checked ? Theme.c.accent : "transparent"
        border.color: c.checked ? Theme.c.accent : Theme.c.border
        border.width: 1.5
        Icon { anchors.centerIn: parent; visible: c.checked; name: "check"; size: 14; color: Theme.c.textOnAccent }
    }
    contentItem: Text {
        leftPadding: c.indicator.width + c.spacing
        text: c.text
        color: Theme.c.text
        font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
        verticalAlignment: Text.AlignVCenter
    }
    opacity: enabled ? 1 : 0.5
}
