import QtQuick
import QtQuick.Controls.Basic as B
import NexusSoftware

B.TextField {
    id: f
    implicitHeight: Theme.controlHeight
    color: Theme.c.text
    placeholderTextColor: Theme.c.textTertiary
    selectionColor: Theme.c.accent
    selectedTextColor: Theme.c.textOnAccent
    font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
    leftPadding: 10; rightPadding: 10
    selectByMouse: true
    background: Rectangle { radius: 8; color: Theme.c.field; border.color: f.activeFocus ? Theme.c.accent : Theme.c.border }
}
