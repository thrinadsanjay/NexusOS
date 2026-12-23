import QtQuick
import QtQuick.Controls.Basic as B
import NexusMedia

// Scrollable library page with a title row (search and Open…).
Item {
    id: page
    property string title: ""
    property bool searchable: true
    default property alias body: content.data
    signal openRequested()
    signal folderRequested()
    signal addFolderRequested()
    signal streamRequested()
    signal playRequested(var paths)
    signal enqueueRequested(var paths)
    signal toast(string text)

    Item {
        id: head
        x: 30; y: 22; width: parent.width - 60; height: 40
        Text { text: page.title; color: Theme.c.text; font.pixelSize: 24; font.weight: Font.Bold; anchors.verticalCenter: parent.verticalCenter }
        Row {
            anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; spacing: 10
            SearchField { visible: page.searchable; width: 320; placeholder: "Search videos and music"; onEdited: t => Library.setQuery(t); Component.onCompleted: text = "" }
            Button2 { text: "Open…"; iconName: "folder"; primary: true; onClicked: openMenu.open() }
        }
        Popover {
            id: openMenu
            x: head.width - width; y: 44; width: 230; padding: 6
            contentItem: Column {
                MenuRow { width: 218; label: "Files…"; iconName: "file"; onClicked: { openMenu.close(); page.openRequested() } }
                MenuRow { width: 218; label: "A folder…"; iconName: "folder"; onClicked: { openMenu.close(); page.folderRequested() } }
                MenuRow { width: 218; label: "Network stream…"; iconName: "link"; onClicked: { openMenu.close(); page.streamRequested() } }
            }
        }
    }
    B.ScrollView {
        id: scroller
        anchors.top: head.bottom; anchors.topMargin: 6
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        contentWidth: availableWidth
        clip: true
        Column {
            id: content
            x: 30; width: scroller.availableWidth - 60
            spacing: 14
            bottomPadding: 30
        }
    }
    Component.onDestruction: Library.setQuery("")
}
