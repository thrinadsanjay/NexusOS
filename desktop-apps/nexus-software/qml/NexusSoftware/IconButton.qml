import QtQuick
import QtQuick.Controls.Basic as B

// Square icon button with tooltip. "osd": light-on-dark styling over video.
B.AbstractButton {
    id: control
    property string iconName: "play"
    property string tip: ""
    property bool active: false
    property bool osd: false
    property bool round: false
    property int iconSize: 20
    property color tint: active ? Theme.c.accent : (osd ? Theme.osd : (hovered ? Theme.c.text : Theme.c.textSecondary))
    implicitWidth: 38
    implicitHeight: 38
    hoverEnabled: true
    focusPolicy: Qt.NoFocus
    Accessible.name: tip
    B.ToolTip.visible: hovered && tip.length > 0
    B.ToolTip.delay: 600
    B.ToolTip.text: tip
    background: Rectangle {
        radius: control.round ? width / 2 : 10
        color: control.round ? (control.osd ? Qt.rgba(1, 1, 1, control.hovered ? 0.22 : 0.14) : Theme.c.accent)
              : control.down ? (control.osd ? Qt.rgba(1, 1, 1, 0.2) : Theme.c.backgroundSecondary)
              : control.hovered ? (control.osd ? Qt.rgba(1, 1, 1, 0.12) : Theme.c.surfaceElevated) : "transparent"
        opacity: control.enabled ? 1 : 0.4
    }
    contentItem: Item {
        Icon { anchors.centerIn: parent; name: control.iconName; size: control.iconSize; color: control.round && !control.osd ? Theme.c.textOnAccent : control.tint }
    }
}
