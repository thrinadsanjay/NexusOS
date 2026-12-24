import QtQuick
import NexusBrowser

Popover {
    id: menu
    property var window
    readonly property var tab: window ? window.current : null
    width: 300
    padding: 6
    component Item2: MenuRow { width: 288; implicitHeight: 34 }
    component Sep: Rectangle { width: 276; x: 6; height: 1; color: Theme.c.border }
    contentItem: Column {
        spacing: 1
        Item2 { label: "New tab"; detail: "Ctrl+T"; iconName: "plus"; onClicked: { menu.close(); menu.window.openTab("nexus://newtab") } }
        Item2 { label: "New window"; detail: "Ctrl+N"; iconName: "newWindow"; onClicked: { menu.close(); App.newWindow(false) } }
        Item2 { label: "New private window"; detail: "Ctrl+Shift+N"; iconName: "mask"; onClicked: { menu.close(); App.newWindow(true) } }
        Sep {}
        Item {
            width: 288; height: 38
            Text { x: 10; anchors.verticalCenter: parent.verticalCenter; text: "Zoom"; color: Theme.c.text; font.pixelSize: 13 }
            Row {
                anchors.right: parent.right; anchors.rightMargin: 4; anchors.verticalCenter: parent.verticalCenter; spacing: 2
                IconButton { implicitWidth: 30; implicitHeight: 30; iconSize: 15; iconName: "minus"; enabled: !!menu.tab && !menu.tab.internal; onClicked: menu.tab.setZoom(menu.tab.zoom - 0.1) }
                Text { width: 50; horizontalAlignment: Text.AlignHCenter; anchors.verticalCenter: parent.verticalCenter; text: menu.tab ? Math.round(menu.tab.zoom * 100) + " %" : ""; color: Theme.c.text; font.pixelSize: 13 }
                IconButton { implicitWidth: 30; implicitHeight: 30; iconSize: 15; iconName: "plus"; enabled: !!menu.tab && !menu.tab.internal; onClicked: menu.tab.setZoom(menu.tab.zoom + 0.1) }
                IconButton { implicitWidth: 30; implicitHeight: 30; iconSize: 15; iconName: "full"; tip: "Full screen (F11)"; onClicked: { menu.close(); menu.window.visibility === 5 ? menu.window.showNormal() : menu.window.showFullScreen() } }
            }
        }
        Sep {}
        Item2 { label: "History"; detail: "Ctrl+H"; iconName: "history"; onClicked: { menu.close(); menu.window.openInternal("history") } }
        Item2 { label: "Bookmarks"; detail: "Ctrl+Shift+O"; iconName: "bookmarks"; onClicked: { menu.close(); menu.window.openInternal("bookmarks") } }
        Item2 { label: "Downloads"; detail: "Ctrl+J"; iconName: "download"; onClicked: { menu.close(); menu.window.openInternal("downloads") } }
        Item2 { label: "Passwords"; iconName: "key"; onClicked: { menu.close(); menu.window.openInternal("settings/passwords") } }
        Sep {}
        Item2 { label: "Find in page"; detail: "Ctrl+F"; iconName: "search"; onClicked: { menu.close(); menu.window.findBarRef.open() } }
        Item2 { label: "Save as PDF"; detail: "Ctrl+P"; iconName: "print"; onClicked: { menu.close(); menu.window.saveAsPdf() } }
        Item2 { label: "Developer tools"; detail: "F12"; iconName: "code"; onClicked: { menu.close(); menu.window.openDevTools() } }
        Sep {}
        Item2 { label: "Settings"; detail: "Ctrl+,"; iconName: "gear"; onClicked: { menu.close(); menu.window.openInternal("settings") } }
        Item2 { label: "Quit"; detail: "Ctrl+Q"; iconName: "close"; onClicked: Qt.quit() }
    }
}
