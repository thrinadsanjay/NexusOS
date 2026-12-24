import QtQuick
import QtQuick.Controls.Basic as B
import NexusBrowser

// Horizontal tabs: pinned tabs as icons, groups with a coloured label, drag to reorder.
Rectangle {
    id: strip
    property var window
    height: window && window.compact ? 36 : 42
    color: window ? window.chromeColor : Theme.c.chrome
    readonly property int pinnedW: 40
    readonly property real avail: width - (privChip.visible ? privChip.width + 8 : 0) - 64 - groupLabelsWidth
    property real groupLabelsWidth: 0
    readonly property int normalCount: {
        let n = 0
        if (!window) return 0
        const m = window.tabModelRef
        for (let i = 0; i < m.count; i++) { const e = m.get(i); if (!e.pinned && !(e.group && window.groups[e.group] && window.groups[e.group].collapsed)) n++ }
        return n
    }
    readonly property int pinnedCount: { let n = 0; if (!window) return 0; for (let i = 0; i < window.tabModelRef.count; i++) if (window.tabModelRef.get(i).pinned) n++; return n }
    readonly property real tabW: Math.max(64, Math.min(232, (avail - pinnedCount * (pinnedW + 2)) / Math.max(1, normalCount) - 2))

    TabMenu { id: tabMenu; window: strip.window }
    GroupMenu { id: groupMenu; window: strip.window }

    Row {
        anchors.left: parent.left; anchors.leftMargin: 8
        anchors.bottom: parent.bottom
        height: parent.height - 6
        spacing: 2
        Rectangle {
            id: privChip
            visible: strip.window && strip.window.isPrivate
            width: privRow.implicitWidth + 18; height: 28; radius: 8
            anchors.verticalCenter: parent.verticalCenter
            color: Qt.rgba(0.54, 0.44, 0.82, 0.18)
            Row { id: privRow; anchors.centerIn: parent; spacing: 6
                Icon { name: "mask"; size: 16; color: Theme.privateTint; anchors.verticalCenter: parent.verticalCenter }
                Text { text: "Private"; color: Theme.privateTint; font.pixelSize: 13; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter } }
        }
        Item { width: privChip.visible ? 6 : 0; height: 1 }
        Repeater {
            id: rep
            model: strip.window ? strip.window.tabModelRef : null
            delegate: Row {
                id: cell
                required property int index
                required property string uid
                required property bool pinned
                required property string group
                readonly property var t: strip.window.tabObj(uid)
                readonly property bool active: uid === strip.window.currentUid
                readonly property var g: group ? strip.window.groups[group] : null
                readonly property bool firstOfGroup: group !== "" && (index === 0 || strip.window.tabModelRef.get(index - 1).group !== group)
                readonly property bool collapsed: !!g && g.collapsed
                height: parent.height
                spacing: 2
                // group label
                Rectangle {
                    visible: cell.firstOfGroup
                    width: visible ? glabel.implicitWidth + 18 : 0
                    onWidthChanged: Qt.callLater(strip.recountLabels)
                    height: 24; radius: 7; anchors.verticalCenter: parent.verticalCenter
                    color: cell.g ? cell.g.color : "transparent"
                    Text { id: glabel; anchors.centerIn: parent; text: cell.group + (cell.collapsed ? "  ·  " + strip.groupSize(cell.group) : ""); color: "#0B171B"; font.pixelSize: 12; font.weight: Font.Bold }
                    MouseArea {
                        anchors.fill: parent; acceptedButtons: Qt.LeftButton | Qt.RightButton
                        onClicked: m => m.button === Qt.RightButton ? groupMenu.popupFor(cell.group) : strip.window.setGroup(cell.group, { collapsed: !cell.collapsed })
                    }
                }
                Rectangle {
                    id: tabRect
                    visible: !cell.collapsed
                    width: visible ? (cell.pinned ? strip.pinnedW : strip.tabW) : 0
                    height: parent.height
                    radius: 9
                    color: cell.active ? (strip.window.isPrivate ? Qt.lighter(strip.window.chromeColor, 1.5) : Theme.c.tabActive) : (hover.hovered ? Qt.rgba(0.5, 0.5, 0.5, 0.12) : "transparent")
                    Rectangle {  // group underline / active accent
                        anchors.bottom: parent.bottom; anchors.horizontalCenter: parent.horizontalCenter
                        width: parent.width - 12; height: 2; radius: 1
                        visible: cell.active || !!cell.g
                        color: cell.g ? cell.g.color : (strip.window.isPrivate ? Theme.privateTint : Theme.c.accent)
                        opacity: cell.active ? 1 : 0.6
                    }
                    Item {
                        anchors.fill: parent; anchors.leftMargin: cell.pinned ? 0 : 11; anchors.rightMargin: 6
                        TabIcon {
                            id: iconBox
                            tab: cell.t; isPrivate: strip.window.isPrivate
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.horizontalCenter: cell.pinned ? parent.horizontalCenter : undefined
                        }
                        Text {
                            visible: !cell.pinned
                            anchors.left: iconBox.right; anchors.leftMargin: 9
                            anchors.right: audio.visible ? audio.left : closeBtn.left; anchors.rightMargin: 4
                            anchors.verticalCenter: parent.verticalCenter
                            text: cell.t ? cell.t.title : ""
                            elide: Text.ElideRight
                            color: cell.active ? Theme.c.text : Theme.c.textSecondary
                            font.pixelSize: 13; font.weight: cell.active ? Font.DemiBold : Font.Normal
                        }
                        IconButton {
                            id: audio
                            visible: !cell.pinned && !!cell.t && (cell.t.audible || cell.t.muted)
                            implicitWidth: 22; implicitHeight: 22; iconSize: 14
                            anchors.right: closeBtn.left; anchors.verticalCenter: parent.verticalCenter
                            iconName: cell.t && cell.t.muted ? "volOff" : "vol"; tip: cell.t && cell.t.muted ? "Unmute" : "Mute"
                            onClicked: cell.t.view.audioMuted = !cell.t.view.audioMuted
                        }
                        IconButton {
                            id: closeBtn
                            visible: !cell.pinned && (cell.active || hover.hovered || strip.tabW > 140)
                            implicitWidth: 22; implicitHeight: 22; iconSize: 14
                            anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                            iconName: "close"; tip: "Close tab (Ctrl+W)"
                            onClicked: strip.window.closeTab(cell.uid)
                        }
                    }
                    HoverHandler { id: hover }
                    B.ToolTip.visible: hover.hovered && !!cell.t && (cell.pinned || strip.tabW < 120)
                    B.ToolTip.delay: 700
                    B.ToolTip.text: cell.t ? cell.t.title : ""
                    MouseArea {
                        anchors.fill: parent
                        anchors.rightMargin: closeBtn.visible ? 30 : 0
                        acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
                        property real pressX: 0
                        onPressed: m => { pressX = m.x; if (m.button === Qt.LeftButton) strip.window.selectTab(cell.uid) }
                        onClicked: m => { if (m.button === Qt.MiddleButton) strip.window.closeTab(cell.uid); else if (m.button === Qt.RightButton) tabMenu.popupFor(cell.uid) }
                        onPositionChanged: m => {
                            if (!(m.buttons & Qt.LeftButton)) return
                            const dx = m.x - pressX, w = tabRect.width
                            if (dx > w * 0.6) { strip.window.moveTab(cell.index, cell.index + 1); pressX += w }
                            else if (dx < -w * 0.6) { strip.window.moveTab(cell.index, cell.index - 1); pressX -= w }
                        }
                    }
                }
            }
        }
        IconButton {
            anchors.verticalCenter: parent.verticalCenter
            implicitWidth: 32; implicitHeight: 32; iconSize: 18
            iconName: "plus"; tip: "New tab (Ctrl+T)"
            onClicked: strip.window.openTab("nexus://newtab")
        }
    }
    function groupSize(name) { let n = 0; for (let i = 0; i < window.tabModelRef.count; i++) if (window.tabModelRef.get(i).group === name) n++; return n }
    function recountLabels() {
        let w = 0
        for (const n in window.groups) w += n.length * 7 + 40
        groupLabelsWidth = w
    }
    Connections { target: strip.window; function onGroupsChanged() { strip.recountLabels() } }
    // double-click on empty strip opens a tab
    MouseArea { anchors.fill: parent; z: -1; onDoubleClicked: strip.window.openTab("nexus://newtab") }
}
