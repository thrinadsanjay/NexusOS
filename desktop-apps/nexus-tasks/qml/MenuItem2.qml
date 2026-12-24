import QtQuick
import QtQuick.Controls.Basic as B
import NexusSoftware

B.MenuItem {
    id: it
    property string iconName: ""
    property string shortcutText: ""
    property bool danger: false
    implicitHeight: visible ? 34 : 0
    height: visible ? implicitHeight : 0
    leftPadding: 10; rightPadding: 10
    arrow: Icon { x: it.width - width - 10; anchors.verticalCenter: parent.verticalCenter; visible: it.subMenu; name: "chev"; size: 14 }
    indicator: Item {}
    contentItem: Item {
        implicitWidth: row.implicitWidth + sc.implicitWidth + 40
        Row {
            id: row
            spacing: 10
            anchors.verticalCenter: parent.verticalCenter
            Item {
                width: 16; height: 16
                anchors.verticalCenter: parent.verticalCenter
                Icon { anchors.centerIn: parent; visible: it.iconName !== "" && !it.checkable; name: it.iconName; size: 16; color: it.danger ? Theme.c.negative : Theme.c.textSecondary }
                Icon { anchors.centerIn: parent; visible: it.checkable && it.checked; name: "check"; size: 16; color: Theme.c.accent }
            }
            Text {
                text: it.text
                color: it.danger ? Theme.c.negative : Theme.c.text
                font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
                anchors.verticalCenter: parent.verticalCenter
            }
        }
        Text {
            id: sc
            anchors.right: parent.right; anchors.rightMargin: it.subMenu ? 18 : 0
            anchors.verticalCenter: parent.verticalCenter
            text: it.shortcutText
            color: Theme.c.textTertiary
            font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
        }
    }
    background: Rectangle {
        radius: 6
        color: it.highlighted ? Theme.c.surfaceElevated : "transparent"
    }
    opacity: enabled ? 1 : 0.45
}
