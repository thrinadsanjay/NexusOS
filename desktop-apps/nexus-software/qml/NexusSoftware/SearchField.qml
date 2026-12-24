import QtQuick
import QtQuick.Controls.Basic as B

Rectangle {
    id: f
    property alias text: input.text
    property string placeholder: "Search"
    signal edited(string text)
    implicitWidth: 320; implicitHeight: Theme.controlHeight
    radius: 8
    color: Theme.c.background
    border.color: input.activeFocus ? Theme.c.accent : Theme.c.border
    Icon { id: ic; name: "search"; size: 16; anchors.left: parent.left; anchors.leftMargin: 10; anchors.verticalCenter: parent.verticalCenter }
    B.TextField {
        id: input
        anchors.left: ic.right; anchors.leftMargin: 4
        anchors.right: parent.right; anchors.rightMargin: 6
        anchors.verticalCenter: parent.verticalCenter
        placeholderText: f.placeholder
        placeholderTextColor: Theme.c.textSecondary
        color: Theme.c.text
        font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
        background: null
        selectByMouse: true
        onTextChanged: f.edited(text)
    }
}
