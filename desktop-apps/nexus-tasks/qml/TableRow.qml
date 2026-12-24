import QtQuick
import QtQuick.Layouts
import NexusSoftware

// A selectable list row: put the cells inside; right-click asks for the menu.
Item {
    id: tr
    property bool selected: false
    default property alias cells: layout.data
    signal pressed()
    signal menuRequested()
    signal activated()
    implicitHeight: 38
    Rectangle {
        anchors.fill: parent
        anchors.leftMargin: 6; anchors.rightMargin: 6
        radius: 6
        color: tr.selected ? Theme.c.backgroundSecondary : ma.containsMouse ? Theme.c.surfaceElevated : "transparent"
    }
    MouseArea {
        id: ma
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onPressed: tr.pressed()
        onClicked: (m) => { if (m.button === Qt.RightButton) tr.menuRequested() }
        onDoubleClicked: tr.activated()
    }
    RowLayout {
        id: layout
        anchors.fill: parent
        anchors.leftMargin: 18; anchors.rightMargin: 18
        spacing: 12
    }
}
