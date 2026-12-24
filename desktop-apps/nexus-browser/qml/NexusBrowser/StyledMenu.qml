import QtQuick
import QtQuick.Controls.Basic as B

// A context menu in the NexusOS style.
B.Menu {
    id: menu
    padding: 6
    implicitWidth: 250
    delegate: B.MenuItem {
        id: mi
        implicitHeight: 34
        implicitWidth: 240
        contentItem: Text {
            leftPadding: 6
            text: mi.text
            color: mi.enabled ? Theme.c.text : Theme.c.textSecondary
            font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        arrow: Text { x: mi.width - width - 10; anchors.verticalCenter: parent.verticalCenter; visible: mi.subMenu; text: "›"; color: Theme.c.textSecondary; font.pixelSize: 16 }
        background: Rectangle { radius: 7; color: mi.highlighted ? Theme.c.surfaceElevated : "transparent" }
    }
    background: Rectangle { implicitWidth: 250; radius: 12; color: Theme.c.popup; border.color: Theme.c.border }
}
