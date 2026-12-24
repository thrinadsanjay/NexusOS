import QtQuick
import QtQuick.Controls.Basic as B
import NexusBrowser

// Shared frame for History / Bookmarks / Downloads: title, search, actions, list area.
Rectangle {
    id: lp
    property var tab
    property string title: ""
    property string iconName: ""
    property alias query: q.text
    property alias actions: acts.data
    default property alias content: body.data
    color: Theme.c.background
    Column {
        id: head
        width: Math.min(900, lp.width - 80)
        x: (lp.width - width) / 2
        topPadding: 30; spacing: 18
        Item {
            width: parent.width; height: 40
            Icon { name: lp.iconName; size: 26; color: Theme.c.accent; anchors.verticalCenter: parent.verticalCenter }
            Text { x: 40; anchors.verticalCenter: parent.verticalCenter; text: lp.title; color: Theme.c.text; font.pixelSize: 24; font.weight: Font.Bold }
            Row { id: acts; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; spacing: 8 }
        }
        Rectangle {
            width: parent.width; height: 42; radius: 21; color: Theme.c.field; border.color: q.activeFocus ? Theme.c.accent : Theme.c.border
            Icon { x: 16; anchors.verticalCenter: parent.verticalCenter; name: "search"; size: 17 }
            B.TextField { id: q; x: 42; width: parent.width - 58; anchors.verticalCenter: parent.verticalCenter; background: null; color: Theme.c.text; font.pixelSize: 14
                placeholderText: "Search " + lp.title.toLowerCase(); placeholderTextColor: Theme.c.textSecondary }
        }
    }
    Item {
        id: body
        anchors.top: head.bottom; anchors.topMargin: 16; anchors.bottom: parent.bottom
        width: head.width; x: head.x
    }
}
