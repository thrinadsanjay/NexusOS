import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusFiles.Backend

// Details: name, date, type and size columns; click a heading to sort.
ListView {
    id: lv
    property Item pane
    readonly property var fm: pane.model
    readonly property bool trashMode: fm.isTrash
    readonly property bool searchMode: fm.searching !== ""
    property int colDate: 170
    property int colType: 160
    property int colSize: 96
    clip: true
    model: fm
    currentIndex: -1
    keyNavigationEnabled: false
    boundsBehavior: Flickable.StopAtBounds
    headerPositioning: ListView.OverlayHeader
    focus: true
    Keys.onPressed: (event) => pane.keyPressed(event)
    B.ScrollBar.vertical: B.ScrollBar { policy: B.ScrollBar.AsNeeded }

    header: Rectangle {
        z: 3
        width: lv.width; height: 34
        color: Theme.c.background
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.c.border }
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 16
            spacing: 0
            HeaderCell { Layout.fillWidth: true; text: "Name"; key: "name" }
            HeaderCell { Layout.preferredWidth: lv.colDate + 40; visible: lv.trashMode || lv.searchMode; text: lv.trashMode ? "Original location" : "Folder"; key: "" }
            HeaderCell { Layout.preferredWidth: lv.colDate; text: lv.trashMode ? "Deleted" : "Date modified"; key: "mtime" }
            HeaderCell { Layout.preferredWidth: lv.colType; visible: !lv.searchMode; text: "Type"; key: "kind" }
            HeaderCell { Layout.preferredWidth: lv.colSize; text: "Size"; key: "size"; alignRight: true }
        }
    }
    component HeaderCell: Item {
        id: hc
        property string text
        property string key
        property bool alignRight: false
        implicitHeight: 34
        Row {
            anchors.verticalCenter: parent.verticalCenter
            anchors.right: hc.alignRight ? parent.right : undefined
            anchors.rightMargin: 4
            spacing: 4
            Text { text: hc.text; color: lv.fm.sortKey === hc.key ? Theme.c.text : Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; font.weight: Font.Medium; anchors.verticalCenter: parent.verticalCenter }
            Icon { visible: lv.fm.sortKey === hc.key; name: lv.fm.sortDescending ? "down" : "up"; size: 12; anchors.verticalCenter: parent.verticalCenter }
        }
        MouseArea { anchors.fill: parent; enabled: hc.key !== ""; cursorShape: Qt.PointingHandCursor; onClicked: lv.fm.sortBy(hc.key) }
    }

    // empty space below the rows: clear the selection, folder menu
    MouseArea {
        z: -1
        width: lv.width; height: Math.max(lv.height, lv.contentHeight)
        y: lv.originY
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onPressed: (mouse) => lv.pane.backgroundClicked(mouse)
    }

    delegate: Item {
        id: row
        required property int index
        required property string name
        required property string path
        required property bool isDir
        required property bool isLink
        required property string sizeText
        required property string dateText
        required property string kind
        required property string mime
        required property string icon
        required property string genericIcon
        required property bool hidden
        required property bool selected
        required property bool thumb
        required property string location
        width: lv.width; height: 36
        readonly property bool isCut: lv.pane.cutPaths.indexOf(path) >= 0
        Rectangle {
            anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8
            radius: 6
            color: row.selected ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.22)
                 : drop.containsDrag ? Theme.c.backgroundSecondary : ma.containsMouse ? Theme.c.surface : "transparent"
            border.color: (lv.currentIndex === row.index && lv.activeFocus) || drop.containsDrag ? Theme.c.accent : "transparent"
            border.width: 1
        }
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 16
            spacing: 0
            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                FileIcon {
                    size: 20; icon: row.icon; generic: row.genericIcon; name: row.name; path: row.path; mime: row.mime
                    opacity: row.hidden || row.isCut ? 0.5 : 1
                    Icon { visible: row.isLink; anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: -3; name: "link"; size: 11; color: Theme.c.text }
                }
                Text {
                    visible: lv.pane.renaming !== row.path
                    Layout.fillWidth: true
                    text: row.name
                    color: row.hidden ? Theme.c.textSecondary : Theme.c.text
                    font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
                    elide: Text.ElideMiddle
                }
                RenameField { visible: lv.pane.renaming === row.path; Layout.fillWidth: true; pane: lv.pane; path: row.path; name: row.name; isDir: row.isDir }
            }
            Cell { Layout.preferredWidth: lv.colDate + 40; visible: lv.trashMode || lv.searchMode; text: lv.trashMode ? row.location.replace(Files.home, "~") : row.location; elide: Text.ElideMiddle }
            Cell { Layout.preferredWidth: lv.colDate; text: row.dateText }
            Cell { Layout.preferredWidth: lv.colType; visible: !lv.searchMode; text: row.kind }
            Cell { Layout.preferredWidth: lv.colSize; text: row.sizeText; horizontalAlignment: Text.AlignRight }
        }
        component Cell: Text {
            color: Theme.c.textSecondary
            font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall + 1
            elide: Text.ElideRight
            rightPadding: 8
        }
        DropArea {
            id: drop
            anchors.fill: parent
            enabled: row.isDir && !lv.trashMode && lv.pane.cutPaths.indexOf(row.path) < 0
            onDropped: (d) => lv.pane.dropInto(row.path, d)
        }
        Item {
            id: dragProxy
            Drag.active: ma.drag.active
            Drag.dragType: Drag.Automatic
            Drag.supportedActions: Qt.CopyAction | Qt.MoveAction | Qt.LinkAction
            Drag.proposedAction: Qt.MoveAction
            Drag.mimeData: ({ "text/uri-list": lv.pane.uriList(lv.fm.selectedPaths) })
            Drag.onDragFinished: { dragProxy.x = 0; dragProxy.y = 0 }
        }
        MouseArea {
            id: ma
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
            drag.target: lv.trashMode || lv.pane.renaming === row.path ? null : dragProxy
            drag.threshold: 8
            onPressed: (mouse) => {
                if (mouse.button === Qt.MiddleButton) { lv.pane.middleClicked(row.index); return }
                if (row.selected && mouse.button === Qt.LeftButton && !(mouse.modifiers & (Qt.ControlModifier | Qt.ShiftModifier))) return
                lv.pane.clicked(row.index, mouse)
            }
            onReleased: (mouse) => {
                if (!drag.active && row.selected && mouse.button === Qt.LeftButton && !(mouse.modifiers & (Qt.ControlModifier | Qt.ShiftModifier)) && lv.fm.selectionCount > 1)
                    lv.pane.clicked(row.index, mouse)
            }
            onDoubleClicked: (mouse) => { if (mouse.button === Qt.LeftButton) lv.pane.activate(row.index) }
        }
    }
}
