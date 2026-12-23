import QtQuick

Rectangle {
    id: t
    property bool checked: false
    signal toggled(bool checked)
    implicitWidth: 38; implicitHeight: 22; radius: 11
    color: checked ? Theme.c.accent : Theme.c.border
    Behavior on color { ColorAnimation { duration: Theme.animationMs } }
    Rectangle {
        width: 16; height: 16; radius: 8; y: 3
        x: t.checked ? t.width - width - 3 : 3
        color: t.checked ? Theme.c.textOnAccent : Theme.c.textSecondary
        Behavior on x { NumberAnimation { duration: Theme.animationMs } }
    }
    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: t.toggled(!t.checked) }
    Accessible.role: Accessible.CheckBox
    Accessible.checked: checked
}
