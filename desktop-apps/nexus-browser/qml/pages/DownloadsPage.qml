import QtQuick
import QtQuick.Controls.Basic as B
import NexusBrowser
import ".."

ListPage {
    id: page
    title: "Downloads"; iconName: "download"
    readonly property var items: Browser.downloads.filter(d => !query || d.name.toLowerCase().includes(query.toLowerCase()))
    actions: [
        Button2 { text: "Open folder"; iconName: "folder"; onClicked: Browser.openDownloadsFolder() },
        Button2 { text: "Clear list"; onClicked: Browser.clearDownloads() }
    ]
    ListView {
        anchors.fill: parent; clip: true; spacing: 6
        model: page.items
        B.ScrollBar.vertical: B.ScrollBar {}
        Text { visible: page.items.length === 0; text: "Nothing downloaded yet"; color: Theme.c.textSecondary; font.pixelSize: 14 }
        delegate: Rectangle {
            required property var modelData
            width: ListView.view.width; height: dr.height + 20; radius: 12
            color: Theme.c.surface; border.color: modelData.state === "held" ? Theme.c.warning : Theme.c.border
            DownloadRow { id: dr; x: 14; y: 10; width: parent.width - 28; d: modelData }
        }
    }
}
