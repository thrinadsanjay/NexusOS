import QtQuick
import QtQuick.Layouts
import NexusSoftware

// A column heading: an optional total above the name (like "12%" over "CPU"); click to sort.
Item {
    id: hc
    property string text
    property string total: ""
    property string sortKey: ""
    property string currentSort: ""
    property bool descending: false
    property bool alignRight: false
    signal sort(string key)
    implicitHeight: 48
    Rectangle { anchors.fill: parent; color: ma.containsMouse && hc.sortKey ? Theme.c.surfaceElevated : "transparent" }
    Column {
        anchors.verticalCenter: parent.verticalCenter
        anchors.left: hc.alignRight ? undefined : parent.left
        anchors.right: hc.alignRight ? parent.right : undefined
        anchors.leftMargin: 10; anchors.rightMargin: 10
        Text {
            visible: hc.total !== ""
            anchors.right: hc.alignRight ? parent.right : undefined
            text: hc.total
            color: Theme.c.text
            font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle; font.weight: Font.DemiBold
        }
        Row {
            anchors.right: hc.alignRight ? parent.right : undefined
            spacing: 4
            Text {
                text: hc.text
                color: hc.currentSort === hc.sortKey && hc.sortKey ? Theme.c.text : Theme.c.textSecondary
                font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                font.weight: hc.currentSort === hc.sortKey && hc.sortKey ? Font.DemiBold : Font.Normal
            }
            Icon {
                visible: hc.currentSort === hc.sortKey && hc.sortKey !== ""
                anchors.verticalCenter: parent.verticalCenter
                name: hc.descending ? "down" : "up"; size: 12; color: Theme.c.textSecondary
            }
        }
    }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; enabled: hc.sortKey !== ""; onClicked: hc.sort(hc.sortKey) }
}
