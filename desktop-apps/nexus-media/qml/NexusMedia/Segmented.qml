import QtQuick

// A row of mutually exclusive choices: model = [{label, value}] or plain strings.
Rectangle {
    id: seg
    property var model: []
    property var value
    signal picked(var value)
    implicitHeight: 30
    implicitWidth: row.implicitWidth + 2
    radius: 8
    color: "transparent"
    border.color: Theme.c.border
    Row {
        id: row
        anchors.centerIn: parent
        Repeater {
            model: seg.model
            delegate: Rectangle {
                required property var modelData
                readonly property var v: typeof modelData === "object" ? modelData.value : modelData
                readonly property bool on: v === seg.value
                width: label.implicitWidth + 20
                height: seg.height - 2
                radius: 7
                color: on ? Theme.c.backgroundSecondary : (ma.containsMouse ? Theme.c.surfaceElevated : "transparent")
                Text {
                    id: label
                    anchors.centerIn: parent
                    text: typeof modelData === "object" ? modelData.label : modelData
                    color: parent.on ? Theme.c.text : Theme.c.textSecondary
                    font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                    font.weight: parent.on ? Font.DemiBold : Font.Normal
                }
                MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; onClicked: seg.picked(parent.v) }
            }
        }
    }
}
