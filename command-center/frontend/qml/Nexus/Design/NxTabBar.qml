import QtQuick
import QtQuick.Controls.Basic as B

B.TabBar {
    id: bar
    property var tabs: []
    property var badges: []   // optional count per tab: a red badge when > 0
    background: Rectangle { color: "transparent"; Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.c.border } }
    Repeater {
        model: bar.tabs
        B.TabButton {
            id: tabButton
            required property string modelData
            required property int index
            readonly property int badge: bar.badges[index] || 0
            text: modelData
            width: implicitWidth
            leftPadding: 12; rightPadding: 12
            font.pixelSize: Theme.fontBody
            font.family: Theme.fontFamily
            contentItem: Row {
                spacing: 6
                Text { anchors.verticalCenter: parent.verticalCenter; text: tabButton.text; font: tabButton.font; color: tabButton.checked ? Theme.c.text : Theme.c.textSecondary }
                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    visible: tabButton.badge > 0
                    width: Math.max(18, badgeText.implicitWidth + 10); height: 18; radius: 9
                    color: Theme.c.negative
                    Text { id: badgeText; anchors.centerIn: parent; text: tabButton.badge; color: "white"; font.family: Theme.fontFamily; font.pixelSize: 11; font.weight: Font.DemiBold }
                }
            }
            background: Rectangle { color: "transparent"; Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 2; color: tabButton.checked ? Theme.c.accent : "transparent" } }
        }
    }
}
