import QtQuick
import QtQuick.Controls.Basic as B
import NexusBrowser

ListPage {
    id: page
    title: "History"; iconName: "history"
    property var items: Browser.history(query)
    Connections { target: Browser; function onHistoryChanged() { page.items = Browser.history(page.query) } }
    onQueryChanged: items = Browser.history(query)
    function day(ts) {
        const d = new Date(ts * 1000), now = new Date()
        const days = Math.floor((new Date(now.getFullYear(), now.getMonth(), now.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 86400000)
        return days === 0 ? "Today" : days === 1 ? "Yesterday" : d.toLocaleDateString(Qt.locale(), "dddd d MMMM")
    }
    actions: [
        Button2 { text: "Clear history"; onClicked: clearMenu.popup() },
        StyledMenu { id: clearMenu
            B.MenuItem { text: "Last hour"; onTriggered: Browser.clearHistory("hour") }
            B.MenuItem { text: "Today"; onTriggered: Browser.clearHistory("day") }
            B.MenuItem { text: "Last week"; onTriggered: Browser.clearHistory("week") }
            B.MenuItem { text: "Everything"; onTriggered: Browser.clearHistory("all") } }
    ]
    ListView {
        anchors.fill: parent
        clip: true
        model: page.items
        B.ScrollBar.vertical: B.ScrollBar {}
        Text { visible: page.items.length === 0; text: page.query ? "Nothing found" : "No history yet"; color: Theme.c.textSecondary; font.pixelSize: 14 }
        delegate: Column {
          id: hrow
          required property var modelData
          required property int index
          readonly property string day: page.day(modelData.last_visit)
          width: ListView.view.width
          Text { visible: hrow.index === 0 || page.day(page.items[hrow.index - 1].last_visit) !== hrow.day; topPadding: 16; bottomPadding: 6; leftPadding: 10; text: hrow.day; color: Theme.c.textSecondary; font.pixelSize: 12; font.weight: Font.Bold }
          Rectangle {
            readonly property var modelData: hrow.modelData
            width: parent.width; height: 44; radius: 8
            color: hma.containsMouse ? Theme.c.surface : "transparent"
            Text { x: 10; width: 60; anchors.verticalCenter: parent.verticalCenter; text: new Date(modelData.last_visit * 1000).toLocaleTimeString(Qt.locale(), "HH:mm"); color: Theme.c.textSecondary; font.pixelSize: 13 }
            Favicon { x: 72; anchors.verticalCenter: parent.verticalCenter; size: 16; title: modelData.title; url: modelData.url }
            Text { x: 100; width: parent.width * 0.5; anchors.verticalCenter: parent.verticalCenter; text: modelData.title || modelData.url; elide: Text.ElideRight; color: Theme.c.text; font.pixelSize: 14 }
            Text { x: 110 + parent.width * 0.5; width: parent.width * 0.5 - 160; anchors.verticalCenter: parent.verticalCenter; text: Browser.hostOf(modelData.url); elide: Text.ElideRight; color: Theme.c.textSecondary; font.pixelSize: 13 }
            MouseArea { id: hma; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.LeftButton | Qt.MiddleButton
                onClicked: m => m.button === Qt.MiddleButton ? page.tab.win.openTab(modelData.url, true) : page.tab.navigate(modelData.url) }
            IconButton { visible: hma.containsMouse || hovered; anchors.right: parent.right; anchors.rightMargin: 6; anchors.verticalCenter: parent.verticalCenter; implicitWidth: 28; implicitHeight: 28; iconSize: 14; iconName: "close"; tip: "Remove"; onClicked: Browser.deleteHistory(modelData.url) }
          }
        }
    }
}
