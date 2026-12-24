import QtQuick

// A compact permission tile: icon, title and state on one line; click cycles Ask → Allowed → Blocked.
Rectangle {
    id: tile
    property string iconName: "video"
    property string label: ""
    property string value: "ask"  // ask | allow | block
    signal cycled(string next)
    implicitHeight: 40
    radius: 10
    readonly property color tone: value === "allow" ? Theme.c.positive : value === "block" ? Theme.c.negative : Theme.c.textSecondary
    color: value === "ask" ? (ma.containsMouse ? Theme.c.surfaceElevated : Theme.c.background) : Qt.rgba(tone.r, tone.g, tone.b, ma.containsMouse ? 0.16 : 0.1)
    border.color: value === "ask" ? Theme.c.border : Qt.rgba(tone.r, tone.g, tone.b, 0.55)
    Row {
        anchors.left: parent.left; anchors.leftMargin: 12; anchors.verticalCenter: parent.verticalCenter
        spacing: 9
        Icon { name: tile.iconName; size: 17; color: tile.value === "ask" ? Theme.c.textSecondary : tile.tone; anchors.verticalCenter: parent.verticalCenter }
        Text { text: tile.label; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.Medium; anchors.verticalCenter: parent.verticalCenter }
    }
    Text {
        anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter
        text: tile.value === "allow" ? "Allowed" : tile.value === "block" ? "Blocked" : "Ask"
        color: tile.tone; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; font.weight: Font.DemiBold
    }
    MouseArea {
        id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
        onClicked: tile.cycled(tile.value === "ask" ? "allow" : tile.value === "allow" ? "block" : "ask")
    }
    Accessible.role: Accessible.Button
    Accessible.name: label + ": " + value
}
