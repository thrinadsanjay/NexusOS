import QtQuick
import QtQuick.Controls.Basic as B
import NexusSoftware

B.Menu {
    id: m
    padding: 6
    implicitWidth: 260
    delegate: MenuItem2 {}
    background: Rectangle {
        implicitWidth: 260
        radius: 10
        color: Theme.c.popup
        border.color: Theme.c.border
    }
}
