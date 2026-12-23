import QtQuick
import QtQuick.Controls.Basic as B
import NexusBrowser

Rectangle {
    id: bb
    property var window
    height: visible ? 32 : 0
    color: window && window.isPrivate ? Qt.lighter(window.chromeColor, 1.5) : Theme.c.tabActive
    StyledMenu { id: folderMenu; property var items: []
        Instantiator {
            model: folderMenu.items
            delegate: B.MenuItem { required property var modelData; text: modelData.title; onTriggered: if (!modelData.folder) bb.window.go(modelData.url) }
            onObjectAdded: (i, o) => folderMenu.insertItem(i, o)
            onObjectRemoved: (i, o) => folderMenu.removeItem(o)
        }
    }
    StyledMenu { id: itemMenu; property var item: ({})
        B.MenuItem { text: "Open in new tab"; onTriggered: bb.window.openTab(itemMenu.item.url, true) }
        B.MenuItem { text: "Open in private window"; onTriggered: App.newPrivateWindowWith([itemMenu.item.url]) }
        B.MenuItem { text: "Delete"; onTriggered: Browser.removeBookmark(itemMenu.item.id) }
    }
    Flow {
        id: row
        anchors.left: parent.left; anchors.leftMargin: 10; anchors.right: parent.right; anchors.rightMargin: 10
        anchors.verticalCenter: parent.verticalCenter
        height: 26; clip: true; spacing: 2
        Repeater {
            model: Browser.bookmarksBar
            delegate: Rectangle {
                required property var modelData
                width: Math.min(190, lbl.implicitWidth + 36); height: 26; radius: 6
                color: bma.containsMouse ? Qt.rgba(0.5, 0.5, 0.5, 0.14) : "transparent"
                Favicon { visible: !modelData.folder; x: 8; anchors.verticalCenter: parent.verticalCenter; size: 14; title: modelData.title; url: modelData.url }
                Icon { visible: modelData.folder; x: 8; anchors.verticalCenter: parent.verticalCenter; size: 14; name: "folder" }
                Text { id: lbl; x: 28; width: parent.width - 34; anchors.verticalCenter: parent.verticalCenter; text: modelData.title; elide: Text.ElideRight; color: Theme.c.text; font.pixelSize: 12 }
                MouseArea {
                    id: bma; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
                    onClicked: m => {
                        if (modelData.folder) { folderMenu.items = Browser.bookmarksIn(modelData.id); folderMenu.popup() }
                        else if (m.button === Qt.RightButton) { itemMenu.item = modelData; itemMenu.popup() }
                        else if (m.button === Qt.MiddleButton) bb.window.openTab(modelData.url, true)
                        else bb.window.go(modelData.url)
                    }
                }
            }
        }
        Text { visible: Browser.bookmarksBar.length === 0; height: 26; verticalAlignment: Text.AlignVCenter; text: "Bookmark pages with the star (Ctrl+D) to keep them here"; color: Theme.c.textSecondary; font.pixelSize: 12 }
    }
}
