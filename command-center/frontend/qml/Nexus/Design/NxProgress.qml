import QtQuick

// Thin bar. As a usage meter (default) it turns amber above 80 % and red above 90 %;
// as task progress (levels: false) it stays accent. indeterminate: a moving segment.
Rectangle {
    id: bar
    property real value: 0  // 0..1
    property bool levels: true
    property bool indeterminate: false
    implicitHeight: 4
    radius: 2
    color: Theme.c.border
    clip: true
    Rectangle {
        visible: !bar.indeterminate
        width: parent.width * Math.max(0, Math.min(1, parent.value))
        height: parent.height
        radius: 2
        color: !bar.levels ? Theme.c.accent : parent.value > 0.9 ? Theme.c.negative : parent.value > 0.8 ? Theme.c.warning : Theme.c.accent
    }
    Rectangle {
        id: runner
        visible: bar.indeterminate
        width: bar.width * 0.25
        height: bar.height
        radius: 2
        color: Theme.c.accent
        NumberAnimation on x {
            running: bar.indeterminate && bar.visible
            loops: Animation.Infinite
            from: -runner.width
            to: bar.width
            duration: 1400
        }
    }
}
