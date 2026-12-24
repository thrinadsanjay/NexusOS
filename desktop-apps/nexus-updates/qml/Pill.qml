import QtQuick
import NexusSoftware

// A rounded filter / view switch.
Rectangle {
    id: p
    property string text: ""
    property bool on: false
    signal clicked()
    width: label.implicitWidth + 28; height: 30; radius: 15
    color: on ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.15) : (ma.containsMouse ? Theme.c.surface : "transparent")
    border.color: on ? Theme.c.accent : Theme.c.border
    Text { id: label; anchors.centerIn: parent; text: p.text; color: p.on ? Theme.c.accent : Theme.c.text; font.pixelSize: 13 }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: p.clicked() }
    Accessible.role: Accessible.Button
    Accessible.name: text
}
