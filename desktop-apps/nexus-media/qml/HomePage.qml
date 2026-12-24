import QtQuick
import NexusMedia

PageBase {
    id: home
    title: "Home"

    Column {
        width: parent.width; spacing: 6
        visible: Library.continueWatching.length > 0
        SectionTitle { text: "Continue watching" }
        CardFlow {
            items: Library.continueWatching
            maxRows: 1
            detailFn: it => it.left + " left" + (it.length ? " of " + it.length : "")
            onPlay: it => home.playRequested([it.path])
        }
    }
    Column {
        width: parent.width; spacing: 6
        visible: Library.recent.length > 0
        SectionTitle { text: "Recently added"; action: "All videos"; onActionClicked: win.page = "videos" }
        CardFlow {
            items: Library.recent
            maxRows: 1
            detailFn: it => (it.kind === "audio" ? "Music" : "Videos") + (it.length ? " · " + it.length : "") + (it.watched ? " · watched" : "")
            onPlay: it => home.playRequested([it.path])
        }
    }
    Column {
        width: parent.width; spacing: 6
        SectionTitle { text: "Folders"; action: Library.folders.length ? "Manage" : ""; onActionClicked: win.page = "folders" }
        Flow {
            width: parent.width; spacing: 12
            Repeater {
                model: Library.folders
                delegate: FolderTile {
                    required property var modelData
                    folder: modelData
                    onClicked: home.playRequested([modelData.path])
                }
            }
            Rectangle {
                width: 250; height: 72; radius: 12
                color: "transparent"; border.color: Theme.c.border; border.width: 1
                Column {
                    anchors.centerIn: parent; spacing: 4
                    Icon { name: "plus"; size: 18; color: Theme.c.accent; anchors.horizontalCenter: parent.horizontalCenter }
                    Text { text: "Add a folder"; color: Theme.c.textSecondary; font.pixelSize: 13 }
                }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: home.addFolderRequested() }
            }
        }
    }
    // first run
    Column {
        visible: Library.empty
        width: parent.width; spacing: 14; topPadding: 40
        Logo { size: 80; anchors.horizontalCenter: parent.horizontalCenter }
        Text { anchors.horizontalCenter: parent.horizontalCenter; text: "Your videos and music, all in one place"; color: Theme.c.text; font.pixelSize: 20; font.weight: Font.DemiBold }
        Text { anchors.horizontalCenter: parent.horizontalCenter; text: "Drop a file anywhere, open one, or let the library watch your Videos and Music folders."; color: Theme.c.textSecondary; font.pixelSize: 14 }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter; spacing: 10
            Button2 { text: "Watch Videos and Music"; primary: true; iconName: "folder"; onClicked: Library.addDefaultFolders() }
            Button2 { text: "Open a file…"; iconName: "file"; onClicked: home.openRequested() }
        }
    }
}
