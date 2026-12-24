import QtQuick
import QtQuick.Controls.Basic as B
import NexusMedia

PageBase {
    id: pg
    title: "Folders"
    searchable: false
    Text { width: parent.width; wrapMode: Text.WordWrap; text: "The library watches these folders for videos and music. Files stay where they are."; color: Theme.c.textSecondary; font.pixelSize: 14 }
    Row {
        spacing: 8
        Button2 { text: "Add a folder…"; iconName: "plus"; primary: true; onClicked: pg.addFolderRequested() }
        Button2 { text: Library.busy ? "Scanning…" : "Scan again"; iconName: "refresh"; enabled: !Library.busy; onClicked: Library.rescan() }
    }
    Repeater {
        model: Library.folders
        delegate: Rectangle {
            required property var modelData
            width: pg.width - 60; height: 64; radius: 12
            color: Theme.c.surface; border.color: Theme.c.border
            FolderTile { x: 0; width: 420; folder: modelData; color: "transparent"; border.width: 0; onClicked: pg.playRequested([modelData.path]) }
            Row {
                anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter; spacing: 6
                Button2 { text: "Play all"; iconName: "play"; onClicked: pg.playRequested([modelData.path]) }
                IconButton { iconName: "trash"; tip: "Stop watching this folder (files are not deleted)"; onClicked: Library.removeFolder(modelData.path) }
            }
        }
    }
}
