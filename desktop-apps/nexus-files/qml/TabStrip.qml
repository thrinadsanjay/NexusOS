import QtQuick
import QtQuick.Layouts
import NexusSoftware

// Tabs along the top, like a browser: click, middle-click to close, + for a new one.
Rectangle {
    id: ts
    property var panes: []
    property int current: 0
    signal selected(int index)
    signal closed(int index)
    signal added()
    color: Theme.c.chrome
    implicitHeight: 42
    Row {
        id: row
        anchors.left: parent.left; anchors.leftMargin: 8
        anchors.bottom: parent.bottom
        spacing: 2
        Repeater {
            model: ts.panes.length
            delegate: Rectangle {
                id: tab
                required property int index
                readonly property Item p: ts.panes[index] || null
                readonly property bool active: index === ts.current
                width: Math.min(220, Math.max(120, (ts.width - 80) / Math.max(1, ts.panes.length)))
                height: 34
                radius: 8
                color: active ? Theme.c.background : (tma.containsMouse ? Theme.c.surface : "transparent")
                Rectangle { visible: tab.active; anchors.bottom: parent.bottom; width: parent.width; height: 8; color: Theme.c.background }
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 4
                    spacing: 8
                    Icon { name: tab.p ? tab.p.tabIcon : "folder"; size: 15; color: tab.active ? Theme.c.accent : Theme.c.textSecondary }
                    Text { Layout.fillWidth: true; text: tab.p ? tab.p.title : ""; color: tab.active ? Theme.c.text : Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; elide: Text.ElideRight }
                    IconButton { visible: ts.panes.length > 1 && (tab.active || tma.containsMouse); implicitWidth: 24; implicitHeight: 24; iconSize: 13; iconName: "close"; tip: "Close tab"; onClicked: ts.closed(tab.index) }
                }
                MouseArea {
                    id: tma
                    anchors.fill: parent; z: -1
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.MiddleButton
                    onClicked: (mouse) => mouse.button === Qt.MiddleButton ? ts.closed(tab.index) : ts.selected(tab.index)
                }
                DropArea { anchors.fill: parent; onEntered: ts.selected(tab.index) }
            }
        }
        IconButton { anchors.verticalCenter: parent.verticalCenter; implicitWidth: 30; implicitHeight: 30; iconSize: 16; iconName: "plus"; tip: "New tab (Ctrl+T)"; onClicked: ts.added() }
    }
}
