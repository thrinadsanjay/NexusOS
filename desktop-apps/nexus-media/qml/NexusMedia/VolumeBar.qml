import QtQuick

Item {
    id: v
    property real value: 100
    property real maximum: 150
    property bool osd: true
    signal moved(real value)
    implicitWidth: 96; implicitHeight: 20
    Rectangle {
        id: groove
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width; height: 4; radius: 2
        color: v.osd ? Qt.rgba(1, 1, 1, 0.25) : Theme.c.border
        Rectangle { width: parent.width * Math.min(1, v.value / v.maximum); height: 4; radius: 2; color: v.value > 100 ? Theme.c.warning : (v.osd ? "#FFFFFF" : Theme.c.accent) }
        Rectangle { // 100 % mark
            x: parent.width * 100 / v.maximum - 1; y: -2; width: 2; height: 8; radius: 1
            color: v.osd ? Qt.rgba(1, 1, 1, 0.45) : Theme.c.textSecondary
        }
    }
    MouseArea {
        anchors.fill: parent
        anchors.topMargin: -6; anchors.bottomMargin: -6
        cursorShape: Qt.PointingHandCursor
        function at(x) { return Math.round(Math.max(0, Math.min(1, x / width)) * v.maximum) }
        onPressed: mouse => v.moved(at(mouse.x))
        onPositionChanged: mouse => { if (pressed) v.moved(at(mouse.x)) }
        onWheel: wheel => v.moved(Math.max(0, Math.min(v.maximum, v.value + (wheel.angleDelta.y > 0 ? 5 : -5))))
    }
    Accessible.role: Accessible.Slider
    Accessible.name: "Volume"
}
