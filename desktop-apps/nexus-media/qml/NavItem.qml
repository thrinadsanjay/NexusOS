import QtQuick
import NexusMedia

Rectangle {
    id: item
    property string label: ""
    property string iconName: ""
    property bool selected: false
    signal clicked()
    width: parent ? parent.width : 200
    height: 38; radius: 8
    color: selected ? Theme.c.backgroundSecondary : (ma.containsMouse ? Theme.c.surfaceElevated : "transparent")
    Row {
        anchors.verticalCenter: parent.verticalCenter; anchors.left: parent.left; anchors.leftMargin: 12
        spacing: 11
        Icon { name: item.iconName; size: 17; color: item.selected ? Theme.c.text : Theme.c.textSecondary; anchors.verticalCenter: parent.verticalCenter }
        Text { text: item.label; color: item.selected ? Theme.c.text : Theme.c.textSecondary; font.pixelSize: 14; font.weight: Font.Medium; anchors.verticalCenter: parent.verticalCenter }
    }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: item.clicked() }
    Accessible.role: Accessible.PageTab
    Accessible.name: label
}
