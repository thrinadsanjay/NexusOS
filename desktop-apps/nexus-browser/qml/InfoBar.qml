import QtQuick
import NexusBrowser

// A slim bar at the top of the page: icon, text, buttons, close.
Rectangle {
    id: bar
    property string iconName: "info"
    property string text: ""
    property var actions: []  // [{label, primary}]
    signal action(int index)
    signal dismissed()
    height: visible ? 46 : 0
    color: Theme.c.popup
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.c.border }
    Icon { x: 16; anchors.verticalCenter: parent.verticalCenter; name: bar.iconName; size: 18; color: Theme.c.accent }
    Text { x: 46; anchors.verticalCenter: parent.verticalCenter; width: parent.width - buttons.width - 80; text: bar.text; elide: Text.ElideRight; color: Theme.c.text; font.pixelSize: 13 }
    Row {
        id: buttons
        anchors.right: parent.right; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter; spacing: 8
        Repeater { model: bar.actions; delegate: Button2 { required property var modelData; required property int index; implicitHeight: 30; text: modelData.label; primary: modelData.primary; onClicked: bar.action(index) } }
        IconButton { implicitWidth: 30; implicitHeight: 30; iconSize: 15; iconName: "close"; tip: "Not now"; onClicked: bar.dismissed() }
    }
}
