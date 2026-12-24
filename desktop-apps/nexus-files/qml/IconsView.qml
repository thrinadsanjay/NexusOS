import QtQuick
import QtQuick.Controls.Basic as B
import NexusSoftware
import NexusFiles.Backend

// Large icons with thumbnails; Ctrl+scroll changes the size.
GridView {
    id: gv
    property Item pane
    readonly property var fm: pane.model
    readonly property int tile: pane.iconSize
    clip: true
    model: fm
    currentIndex: -1
    keyNavigationEnabled: false
    boundsBehavior: Flickable.StopAtBounds
    cellWidth: Math.max(tile + 48, 112)
    cellHeight: tile + 62
    leftMargin: 12; topMargin: 10; rightMargin: 12; bottomMargin: 10
    focus: true
    Keys.onPressed: (event) => pane.keyPressed(event)
    B.ScrollBar.vertical: B.ScrollBar { policy: B.ScrollBar.AsNeeded }

    MouseArea {
        z: -1
        width: gv.width; height: Math.max(gv.height, gv.contentHeight + 40)
        y: gv.originY - gv.topMargin
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onPressed: (mouse) => gv.pane.backgroundClicked(mouse)
        onWheel: (wheel) => {
            if (wheel.modifiers & Qt.ControlModifier) {
                var s = Math.max(48, Math.min(192, gv.pane.iconSize + (wheel.angleDelta.y > 0 ? 16 : -16)))
                gv.pane.iconSize = s
                Files.setSetting("iconSize", s)
            } else wheel.accepted = false
        }
    }

    delegate: Item {
        id: cell
        required property int index
        required property string name
        required property string path
        required property bool isDir
        required property bool isLink
        required property string mime
        required property string icon
        required property string genericIcon
        required property bool hidden
        required property bool selected
        required property bool thumb
        required property string sizeText
        width: gv.cellWidth; height: gv.cellHeight
        readonly property bool isCut: gv.pane.cutPaths.indexOf(path) >= 0
        Rectangle {
            anchors.fill: parent; anchors.margins: 3
            radius: 8
            color: cell.selected ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.22)
                 : drop.containsDrag ? Theme.c.backgroundSecondary : ma.containsMouse ? Theme.c.surface : "transparent"
            border.color: (gv.currentIndex === cell.index && gv.activeFocus) || drop.containsDrag ? Theme.c.accent : "transparent"
        }
        FileIcon {
            id: fi
            anchors.horizontalCenter: parent.horizontalCenter
            y: 8
            size: gv.tile
            icon: cell.icon; generic: cell.genericIcon; name: cell.name; path: cell.path; mime: cell.mime; thumb: cell.thumb
            opacity: cell.hidden || cell.isCut ? 0.5 : 1
            Icon { visible: cell.isLink; anchors.right: parent.right; anchors.bottom: parent.bottom; name: "link"; size: 14; color: Theme.c.text }
        }
        Text {
            visible: gv.pane.renaming !== cell.path
            anchors.top: fi.bottom; anchors.topMargin: 6
            anchors.left: parent.left; anchors.right: parent.right; anchors.margins: 6
            text: cell.name
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideMiddle
            color: cell.hidden ? Theme.c.textSecondary : Theme.c.text
            font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall + 1
        }
        RenameField {
            visible: gv.pane.renaming === cell.path
            anchors.top: fi.bottom; anchors.topMargin: 4
            anchors.left: parent.left; anchors.right: parent.right; anchors.margins: 2
            pane: gv.pane; path: cell.path; name: cell.name; isDir: cell.isDir
        }
        DropArea {
            id: drop
            anchors.fill: parent
            enabled: cell.isDir && !gv.fm.isTrash && !cell.isCut
            onDropped: (d) => gv.pane.dropInto(cell.path, d)
        }
        Item {
            id: dragProxy
            Drag.active: ma.drag.active
            Drag.dragType: Drag.Automatic
            Drag.supportedActions: Qt.CopyAction | Qt.MoveAction | Qt.LinkAction
            Drag.proposedAction: Qt.MoveAction
            Drag.mimeData: ({ "text/uri-list": gv.pane.uriList(gv.fm.selectedPaths) })
            Drag.onDragFinished: { dragProxy.x = 0; dragProxy.y = 0 }
        }
        MouseArea {
            id: ma
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
            drag.target: gv.fm.isTrash || gv.pane.renaming === cell.path ? null : dragProxy
            drag.threshold: 8
            onPressed: (mouse) => {
                if (mouse.button === Qt.MiddleButton) { gv.pane.middleClicked(cell.index); return }
                if (cell.selected && mouse.button === Qt.LeftButton && !(mouse.modifiers & (Qt.ControlModifier | Qt.ShiftModifier))) return
                gv.pane.clicked(cell.index, mouse)
            }
            onReleased: (mouse) => {
                if (!drag.active && cell.selected && mouse.button === Qt.LeftButton && !(mouse.modifiers & (Qt.ControlModifier | Qt.ShiftModifier)) && gv.fm.selectionCount > 1)
                    gv.pane.clicked(cell.index, mouse)
            }
            onDoubleClicked: (mouse) => { if (mouse.button === Qt.LeftButton) gv.pane.activate(cell.index) }
            onWheel: (wheel) => wheel.accepted = false
        }
        B.ToolTip.visible: ma.containsMouse && !ma.pressed && cell.name.length > 24
        B.ToolTip.delay: 800
        B.ToolTip.text: cell.name
    }
}
