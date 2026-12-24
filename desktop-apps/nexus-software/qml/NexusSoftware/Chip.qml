import QtQuick

Rectangle {
    id: chip
    property string text: ""
    property color tint: Theme.c.textSecondary
    property string iconName: ""
    implicitHeight: 22
    implicitWidth: row.implicitWidth + 18
    radius: 11
    color: Qt.rgba(tint.r, tint.g, tint.b, 0.16)
    Row {
        id: row
        anchors.centerIn: parent
        spacing: 5
        Icon { visible: chip.iconName !== ""; name: chip.iconName; size: 12; color: chip.tint; anchors.verticalCenter: parent.verticalCenter }
        Text { text: chip.text; color: chip.tint; font.family: Theme.fontFamily; font.pixelSize: 12; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
    }
}
