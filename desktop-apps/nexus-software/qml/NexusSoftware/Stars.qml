import QtQuick

Row {
    id: stars
    property real value: 0
    property int count: 0
    property bool showCount: false
    spacing: 6
    visible: value > 0
    Row {
        spacing: 1
        anchors.verticalCenter: parent.verticalCenter
        Repeater {
            model: 5
            Text {
                text: "★"
                font.pixelSize: 13
                color: index < Math.round(stars.value) ? Theme.c.warning : Theme.c.border
            }
        }
    }
    Text {
        anchors.verticalCenter: parent.verticalCenter
        text: stars.value.toFixed(1) + (stars.showCount ? "  ·  " + stars.count.toLocaleString(Qt.locale(), "f", 0) + " ratings (ODRS)" : "")
        color: Theme.c.textSecondary
        font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
    }
}
