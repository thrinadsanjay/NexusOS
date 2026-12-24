import QtQuick
import QtQuick.Controls.Basic as B
import NexusBrowser

ListPage {
    id: page
    title: "Bookmarks"; iconName: "bookmarks"
    property int folder: 1
    property var folders: Browser.folders
    property var items: query ? Browser.allBookmarks(query) : Browser.bookmarksIn(folder)
    Connections { target: Browser; function onBookmarksChanged() { page.refresh() } }
    function refresh() { folders = Browser.folders; items = query ? Browser.allBookmarks(query) : Browser.bookmarksIn(folder) }
    onQueryChanged: refresh()
    onFolderChanged: refresh()
    actions: [ Button2 { text: "New folder"; iconName: "folder"; onClicked: { Browser.addFolder("New folder", page.folder); page.refresh() } } ]
    Row {
        anchors.fill: parent; spacing: 20
        ListView {
            width: 210; height: parent.height; clip: true
            model: page.folders
            delegate: Rectangle {
                required property var modelData
                width: 210; height: 36; radius: 8
                color: page.folder === modelData.id && !page.query ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.16) : "transparent"
                Icon { x: 10 + modelData.depth * 14; anchors.verticalCenter: parent.verticalCenter; name: "folder"; size: 16; color: page.folder === modelData.id ? Theme.c.accent : Theme.c.textSecondary }
                Text { x: 36 + modelData.depth * 14; width: parent.width - x - 8; anchors.verticalCenter: parent.verticalCenter; text: modelData.title; elide: Text.ElideRight; color: Theme.c.text; font.pixelSize: 14 }
                MouseArea { anchors.fill: parent; onClicked: { page.query = ""; page.folder = modelData.id } }
            }
        }
        ListView {
            id: list
            width: parent.width - 230; height: parent.height; clip: true
            model: page.items
            B.ScrollBar.vertical: B.ScrollBar {}
            Text { visible: page.items.length === 0; text: page.query ? "Nothing found" : "This folder is empty"; color: Theme.c.textSecondary; font.pixelSize: 14 }
            delegate: Rectangle {
                id: row
                required property var modelData
                property bool editing: false
                width: list.width; height: editing ? 92 : 44; radius: 8
                color: bma.containsMouse || editing ? Theme.c.surface : "transparent"
                Favicon { visible: !modelData.folder; x: 10; y: 14; size: 16; title: modelData.title; url: modelData.url }
                Icon { visible: modelData.folder; x: 10; y: 14; size: 16; name: "folder" }
                Text { visible: !row.editing; x: 38; width: parent.width * 0.45; y: 13; text: modelData.title; elide: Text.ElideRight; color: Theme.c.text; font.pixelSize: 14 }
                Text { visible: !row.editing; x: 48 + parent.width * 0.45; width: parent.width * 0.55 - 130; y: 14; text: modelData.url.replace(/^https?:\/\/(www\.)?/, ""); elide: Text.ElideRight; color: Theme.c.textSecondary; font.pixelSize: 13 }
                MouseArea { id: bma; anchors.fill: parent; hoverEnabled: true; enabled: !row.editing; acceptedButtons: Qt.LeftButton | Qt.MiddleButton
                    onClicked: m => { if (modelData.folder) page.folder = modelData.id; else if (m.button === Qt.MiddleButton) page.tab.win.openTab(modelData.url, true); else page.tab.navigate(modelData.url) } }
                Column {
                    visible: row.editing; x: 38; y: 8; width: parent.width - 150; spacing: 6
                    B.TextField { id: et; width: parent.width; text: row.modelData.title; color: Theme.c.text; background: Rectangle { radius: 6; color: Theme.c.field; border.color: Theme.c.border } }
                    B.TextField { id: eu; visible: !row.modelData.folder; width: parent.width; text: row.modelData.url; color: Theme.c.text; background: Rectangle { radius: 6; color: Theme.c.field; border.color: Theme.c.border } }
                }
                Row {
                    anchors.right: parent.right; anchors.rightMargin: 6; y: 8; spacing: 2
                    visible: bma.containsMouse || row.editing || hovered
                    property bool hovered: false
                    IconButton { visible: row.editing; implicitWidth: 28; implicitHeight: 28; iconSize: 14; iconName: "check"; tip: "Save"; onClicked: { Browser.editBookmark(row.modelData.id, et.text, eu.text); row.editing = false } }
                    IconButton { visible: !row.editing; implicitWidth: 28; implicitHeight: 28; iconSize: 14; iconName: "edit"; tip: "Edit"; onClicked: row.editing = true }
                    IconButton { implicitWidth: 28; implicitHeight: 28; iconSize: 14; iconName: "trash"; tip: "Delete"; onClicked: Browser.removeBookmark(row.modelData.id) }
                }
            }
        }
    }
}
