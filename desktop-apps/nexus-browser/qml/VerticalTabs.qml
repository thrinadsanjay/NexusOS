import QtQuick
import QtQuick.Controls.Basic as B
import NexusBrowser

// Vertical tabs: pinned icons on top, then tabs with group headers. Collapses to icons.
Rectangle {
    id: side
    property var window
    property bool narrow: false
    width: narrow ? 56 : 240
    color: window ? window.chromeColor : Theme.c.chrome
    Behavior on width { NumberAnimation { duration: Theme.animationMs } }
    TabMenu { id: tabMenu; window: side.window }
    GroupMenu { id: groupMenu; window: side.window }
    Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Qt.rgba(0, 0, 0, Theme.dark ? 0.35 : 0.08) }

    Column {
        id: head
        width: parent.width - 1
        topPadding: 8; spacing: 6
        Row {
            x: 8; spacing: 4
            IconButton { iconName: "sidebar"; tip: side.narrow ? "Expand tabs" : "Collapse tabs"; implicitWidth: 34; implicitHeight: 34; onClicked: side.narrow = !side.narrow }
            Rectangle {
                visible: !side.narrow && side.window && side.window.isPrivate
                width: 80; height: 28; radius: 8; anchors.verticalCenter: parent.verticalCenter
                color: Qt.rgba(0.54, 0.44, 0.82, 0.18)
                Row { anchors.centerIn: parent; spacing: 6
                    Icon { name: "mask"; size: 15; color: Theme.privateTint; anchors.verticalCenter: parent.verticalCenter }
                    Text { text: "Private"; color: Theme.privateTint; font.pixelSize: 12; font.weight: Font.DemiBold } }
            }
        }
        Flow {  // pinned
            x: 8; width: parent.width - 16; spacing: 4
            Repeater {
                model: side.window ? side.window.tabModelRef : null
                delegate: Rectangle {
                    required property string uid
                    required property bool pinned
                    readonly property var t: side.window.tabObj(uid)
                    visible: pinned; width: visible ? 40 : 0; height: visible ? 34 : 0; radius: 8
                    color: uid === side.window.currentUid ? Theme.c.tabActive : (pma.containsMouse ? Qt.rgba(0.5, 0.5, 0.5, 0.12) : "transparent")
                    TabIcon { anchors.centerIn: parent; tab: parent.t; isPrivate: side.window.isPrivate }
                    MouseArea { id: pma; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.LeftButton | Qt.RightButton
                        onClicked: m => m.button === Qt.RightButton ? tabMenu.popupFor(parent.uid) : side.window.selectTab(parent.uid) }
                }
            }
        }
    }
    ListView {
        id: list
        anchors.top: head.bottom; anchors.topMargin: 6
        anchors.bottom: newTab.top; anchors.bottomMargin: 6
        width: parent.width - 1
        clip: true
        model: side.window ? side.window.tabModelRef : null
        spacing: 2
        B.ScrollBar.vertical: B.ScrollBar {}
        delegate: Column {
            id: cell
            required property int index
            required property string uid
            required property bool pinned
            required property string group
            readonly property var t: side.window.tabObj(uid)
            readonly property var g: group ? side.window.groups[group] : null
            readonly property bool firstOfGroup: group !== "" && (index === 0 || side.window.tabModelRef.get(index - 1).group !== group)
            readonly property bool collapsed: !!g && g.collapsed
            readonly property bool active: uid === side.window.currentUid
            width: list.width
            visible: !pinned
            height: visible ? implicitHeight : 0
            Item {
                visible: cell.firstOfGroup
                width: parent.width; height: visible ? 30 : 0
                Rectangle { x: 12; width: 10; height: 10; radius: 5; color: cell.g ? cell.g.color : "transparent"; anchors.verticalCenter: parent.verticalCenter }
                Text { visible: !side.narrow; x: 30; anchors.verticalCenter: parent.verticalCenter; text: cell.group + (cell.collapsed ? " ▸" : " ▾"); color: Theme.c.textSecondary; font.pixelSize: 12; font.weight: Font.Bold }
                MouseArea { anchors.fill: parent; acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onClicked: m => m.button === Qt.RightButton ? groupMenu.popupFor(cell.group) : side.window.setGroup(cell.group, { collapsed: !cell.collapsed }) }
            }
            Rectangle {
                visible: !cell.collapsed
                x: 8; width: parent.width - 16; height: visible ? (side.window.compact ? 32 : 36) : 0; radius: 8
                color: cell.active ? Theme.c.tabActive : (ma.containsMouse ? Qt.rgba(0.5, 0.5, 0.5, 0.12) : "transparent")
                Rectangle { visible: !!cell.g; width: 3; height: parent.height - 12; radius: 1.5; anchors.verticalCenter: parent.verticalCenter; color: cell.g ? cell.g.color : "transparent" }
                TabIcon { id: fi; x: side.narrow ? (parent.width - 16) / 2 : 12; anchors.verticalCenter: parent.verticalCenter; tab: cell.t; isPrivate: side.window.isPrivate }
                Text {
                    visible: !side.narrow
                    anchors.left: fi.right; anchors.leftMargin: 10; anchors.right: cl.left; anchors.rightMargin: 4; anchors.verticalCenter: parent.verticalCenter
                    text: cell.t ? cell.t.title : ""; elide: Text.ElideRight
                    color: cell.active ? Theme.c.text : Theme.c.textSecondary; font.pixelSize: 13; font.weight: cell.active ? Font.DemiBold : Font.Normal
                }
                MouseArea {
                    id: ma; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
                    onClicked: m => m.button === Qt.RightButton ? tabMenu.popupFor(cell.uid) : m.button === Qt.MiddleButton ? side.window.closeTab(cell.uid) : side.window.selectTab(cell.uid)
                }
                IconButton { id: cl; visible: !side.narrow && (ma.containsMouse || cell.active); anchors.right: parent.right; anchors.rightMargin: 4; anchors.verticalCenter: parent.verticalCenter; implicitWidth: 24; implicitHeight: 24; iconSize: 14; iconName: "close"; onClicked: side.window.closeTab(cell.uid) }
            }
        }
    }
    Rectangle {
        id: newTab
        anchors.bottom: parent.bottom; anchors.bottomMargin: 10
        x: 8; width: parent.width - 17; height: 34; radius: 8
        color: nma.containsMouse ? Qt.rgba(0.5, 0.5, 0.5, 0.12) : "transparent"
        Row { x: side.narrow ? (parent.width - 18) / 2 : 12; anchors.verticalCenter: parent.verticalCenter; spacing: 10
            Icon { name: "plus"; size: 18 }
            Text { visible: !side.narrow; text: "New tab"; color: Theme.c.textSecondary; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter } }
        MouseArea { id: nma; anchors.fill: parent; hoverEnabled: true; onClicked: side.window.openTab("nexus://newtab") }
    }
}
