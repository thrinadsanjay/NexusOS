import QtQuick

// One selectable row in a popover list: label, optional detail, check mark when selected.
Rectangle {
    id: row
    property string label: ""
    property string detail: ""
    property string iconName: ""
    property bool selected: false
    signal clicked()
    implicitHeight: 36
    implicitWidth: 240
    radius: 8
    color: selected ? Theme.c.surfaceElevated : (ma.containsMouse ? Qt.rgba(1, 1, 1, Theme.dark ? 0.04 : 0) : "transparent")
    Row {
        anchors.left: parent.left; anchors.leftMargin: 10
        anchors.right: check.left; anchors.rightMargin: 8
        anchors.verticalCenter: parent.verticalCenter
        spacing: 8
        Icon { visible: row.iconName !== ""; name: row.iconName; size: 16; anchors.verticalCenter: parent.verticalCenter }
        Text {
            width: parent.width - (row.iconName !== "" ? 24 : 0)
            elide: Text.ElideRight
            textFormat: Text.StyledText
            text: row.label + (row.detail ? ' <font color="' + Theme.c.textSecondary + '">· ' + row.detail + '</font>' : "")
            color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
            anchors.verticalCenter: parent.verticalCenter
        }
    }
    Icon { id: check; visible: row.selected; name: "check"; color: Theme.c.accent; size: 16; anchors.right: parent.right; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: row.clicked() }
    Accessible.role: Accessible.MenuItem
    Accessible.name: label
}
