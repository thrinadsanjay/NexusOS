import QtQuick
import QtQuick.Controls.Basic as B

B.AbstractButton {
    id: control
    property string iconName: ""
    property bool primary: false
    property bool flat: false
    implicitHeight: Theme.controlHeight
    implicitWidth: row.implicitWidth + 28
    hoverEnabled: true
    background: Rectangle {
        radius: 8
        color: control.primary ? (control.hovered ? Qt.lighter(Theme.c.accent, 1.08) : Theme.c.accent)
              : control.flat ? (control.hovered ? Theme.c.surfaceElevated : "transparent")
              : (control.hovered ? Theme.c.backgroundSecondary : Theme.c.surfaceElevated)
        border.width: control.primary || control.flat ? 0 : 1
        border.color: Theme.c.border
        opacity: control.enabled ? 1 : 0.5
    }
    contentItem: Item {
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 7
            Icon { visible: control.iconName !== ""; name: control.iconName; size: 15; anchors.verticalCenter: parent.verticalCenter; color: control.primary ? Theme.c.textOnAccent : Theme.c.text }
            Text { text: control.text; color: control.primary ? Theme.c.textOnAccent : Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: control.primary ? Font.DemiBold : Font.Medium; anchors.verticalCenter: parent.verticalCenter }
        }
    }
}
