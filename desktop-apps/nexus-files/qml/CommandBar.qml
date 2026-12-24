import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusFiles.Backend

// New, cut, copy, paste, rename, delete, sort, view and more; the details pane on the right.
Rectangle {
    id: cb
    property Item pane
    readonly property var fm: pane ? pane.model : null
    readonly property int sel: fm ? fm.selectionCount : 0
    readonly property bool folder: pane ? pane.isFolder : false
    readonly property bool trash: fm ? fm.isTrash : false
    implicitHeight: 48
    color: Theme.c.background
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.c.border }
    RowLayout {
        anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12
        spacing: 2
        Button2 {
            visible: !cb.trash
            text: "New"; iconName: "plus"; flat: true
            enabled: cb.folder && cb.fm.writable
            onClicked: newMenu.popup(this, 0, height + 4)
            Menu2 {
                id: newMenu
                MenuItem2 { text: "Folder"; iconName: "newFolder"; shortcutText: "Ctrl+Shift+N"; onTriggered: cb.pane.newFolder() }
                MenuItem2 { text: "Text file"; iconName: "file"; onTriggered: cb.pane.newFile() }
            }
        }
        Bar { visible: !cb.trash }
        IconButton { visible: !cb.trash; iconName: "cut"; tip: "Cut (Ctrl+X)"; enabled: cb.sel > 0 && cb.folder; onClicked: window.cutOrCopy(true) }
        IconButton { visible: !cb.trash; iconName: "copy"; tip: "Copy (Ctrl+C)"; enabled: cb.sel > 0; onClicked: window.cutOrCopy(false) }
        IconButton { visible: !cb.trash; iconName: "paste"; tip: "Paste (Ctrl+V)"; enabled: Files.canPaste && cb.folder && cb.fm.writable; onClicked: Files.paste(cb.pane.path) }
        IconButton { visible: !cb.trash; iconName: "edit"; tip: "Rename (F2)"; enabled: cb.sel === 1; onClicked: cb.pane.startRename() }
        IconButton { visible: !cb.trash; iconName: "trash"; tip: "Delete (Del)"; enabled: cb.sel > 0; onClicked: window.deleteSelection(false) }
        Button2 { visible: cb.trash; text: "Restore"; iconName: "restore"; flat: true; enabled: cb.sel > 0; onClicked: Files.restore(cb.fm.selectedPaths) }
        Button2 { visible: cb.trash; text: "Delete"; iconName: "close"; flat: true; enabled: cb.sel > 0; onClicked: window.confirmDeleteFromTrash() }
        Button2 { visible: cb.trash; text: "Empty trash"; iconName: "trash"; flat: true; enabled: cb.fm && cb.fm.count > 0; onClicked: window.confirmEmptyTrash() }
        Bar {}
        Button2 {
            text: "Sort"; iconName: "sort"; flat: true
            enabled: cb.folder || cb.trash
            onClicked: window.sortMenu.popup(this, 0, height + 4)
        }
        Button2 {
            text: "View"; iconName: cb.pane && cb.pane.viewMode === "icons" ? "grid" : "list"; flat: true
            onClicked: window.viewMenu.popup(this, 0, height + 4)
        }
        IconButton {
            iconName: "more"; tip: "More"
            onClicked: window.moreMenu.popup(this, 0, height + 4)
        }
        Item { Layout.fillWidth: true }
        Button2 {
            text: "Details"; iconName: "panel"; flat: !window.previewOn
            onClicked: window.togglePreview()
        }
    }
    component Bar: Rectangle { implicitWidth: 1; implicitHeight: 22; color: Theme.c.border; Layout.leftMargin: 6; Layout.rightMargin: 6 }
}
