import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusTasks.Backend

// Apps, background and system processes with CPU, memory and disk; groups expand to their
// processes. Right-click for End task, End process tree, Priority and Open file location.
Item {
    id: page
    property string query: ""
    property string selectedKey: ""
    readonly property var selected: { Tasks.processes.count; Tasks.perf; return selectedKey ? Tasks.processes.get(Tasks.processes.rowOf(selectedKey)) : ({}) }
    readonly property bool canEnd: selected.kind === "group" || selected.kind === "process"
    readonly property int statusWidth: width > 860 ? 120 : 0

    property Component actions: Component {
        RowLayout {
            spacing: 6
            Button2 { text: "Run new task"; iconName: "plus"; flat: true; onClicked: runDialog.open() }
            Button2 { text: "End task"; iconName: "endTask"; enabled: page.canEnd; onClicked: page.end(page.selectedKey, false) }
        }
    }

    function end(key, tree) {
        const row = Tasks.processes.get(Tasks.processes.rowOf(key))
        if (!row.key) return
        if (tree || row.section === "system") {
            confirm.ask(tree ? "End process tree of " + row.name + "?" : "End " + row.name + "?",
                        tree ? "Every process it started ends too. Unsaved work in them is lost."
                             : "This is a system process. Ending it can make the system unstable.",
                        tree ? "End process tree" : "End process", () => Tasks.endTask(key, tree))
        } else {
            Tasks.endTask(key, false)
        }
    }
    function smokeExpand() {
        for (let i = 0; i < Tasks.processes.count; ++i) {
            const r = Tasks.processes.get(i)
            if (r.kind === "group" && r.count > 1) { if (!r.expanded) Tasks.toggle(r.key); selectedKey = r.key; return }
        }
    }
    function closeMenus() { menu.close() }
    function smokeMenu() {
        for (let i = 0; i < Tasks.processes.count; ++i) {
            const r = Tasks.processes.get(i)
            if (r.kind === "group") { selectedKey = r.key; list.positionViewAtIndex(i, ListView.Contain); menu.popup(list, 260, 140); return }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // column headings with totals
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 12; Layout.rightMargin: 12
            spacing: 0
            HeaderCell { Layout.fillWidth: true; text: "Name"; sortKey: "name"; currentSort: Tasks.sortKey; descending: Tasks.sortDescending; onSort: (k) => Tasks.setSort(k) }
            HeaderCell { Layout.preferredWidth: page.statusWidth; visible: page.statusWidth > 0; text: "Status"; sortKey: "status"; currentSort: Tasks.sortKey; descending: Tasks.sortDescending; onSort: (k) => Tasks.setSort(k) }
            HeaderCell { Layout.preferredWidth: 96; alignRight: true; text: "CPU"; total: Math.round(Tasks.totals.cpu || 0) + "%"; sortKey: "cpu"; currentSort: Tasks.sortKey; descending: Tasks.sortDescending; onSort: (k) => Tasks.setSort(k) }
            HeaderCell { Layout.preferredWidth: 112; alignRight: true; text: "Memory"; total: Math.round(Tasks.totals.memory || 0) + "%"; sortKey: "memory"; currentSort: Tasks.sortKey; descending: Tasks.sortDescending; onSort: (k) => Tasks.setSort(k) }
            HeaderCell { Layout.preferredWidth: 104; alignRight: true; text: "Disk"; total: Math.round(Tasks.totals.disk || 0) + "%"; sortKey: "disk"; currentSort: Tasks.sortKey; descending: Tasks.sortDescending; onSort: (k) => Tasks.setSort(k) }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.border }

        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: Tasks.processes
            boundsBehavior: Flickable.StopAtBounds
            focus: true
            reuseItems: true
            B.ScrollBar.vertical: B.ScrollBar {}
            Keys.onUpPressed: page.step(-1)
            Keys.onDownPressed: page.step(1)
            Keys.onReturnPressed: if (page.selected.kind === "group" && page.selected.count > 1) Tasks.toggle(page.selectedKey)
            Keys.onDeletePressed: if (page.canEnd) page.end(page.selectedKey, false)
            Keys.onMenuPressed: if (page.canEnd) menu.popup(list, 200, 40)

            delegate: Item {
                id: row
                required property int index
                required property string kind
                required property string key
                required property string section
                required property string name
                required property string icon
                required property string iconLabel
                required property int count
                required property int depth
                required property bool expanded
                required property string status
                required property string cpuText
                required property string memoryText
                required property string diskText
                required property real cpuHeat
                required property real memoryHeat
                required property real diskHeat
                width: list.width
                height: kind === "header" ? 40 : 34
                readonly property bool isSelected: page.selectedKey === key

                Text {
                    visible: row.kind === "header"
                    anchors.left: parent.left; anchors.leftMargin: 22
                    anchors.bottom: parent.bottom; anchors.bottomMargin: 8
                    text: row.name
                    color: Theme.c.text
                    font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.DemiBold
                }

                Rectangle {
                    visible: row.kind !== "header"
                    anchors.fill: parent
                    anchors.leftMargin: 6; anchors.rightMargin: 6
                    radius: 6
                    color: row.isSelected ? Theme.c.backgroundSecondary : hover.containsMouse ? Theme.c.surfaceElevated : "transparent"
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 6
                        spacing: 0
                        Item {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: row.depth * 28
                                spacing: 8
                                Item {
                                    implicitWidth: 18; implicitHeight: 18
                                    Icon {
                                        anchors.centerIn: parent
                                        visible: row.kind === "group" && row.count > 1
                                        name: "chev"; size: 14
                                        rotation: row.expanded ? 90 : 0
                                        Behavior on rotation { NumberAnimation { duration: Theme.animationMs } }
                                    }
                                    MouseArea { anchors.fill: parent; enabled: row.kind === "group" && row.count > 1; onClicked: Tasks.toggle(row.key) }
                                }
                                Item {
                                    implicitWidth: 20; implicitHeight: 20
                                    Image {
                                        anchors.fill: parent
                                        visible: row.section === "apps"
                                        sourceSize: Qt.size(40, 40)
                                        source: row.section === "apps" ? "image://appicon/" + encodeURIComponent(row.icon + "|" + row.iconLabel) : ""
                                        asynchronous: true
                                    }
                                    Icon { anchors.centerIn: parent; visible: row.section !== "apps"; name: row.section === "system" ? "gear" : "pkg"; size: 17 }
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: row.name + (row.kind === "group" && row.count > 1 ? "  (" + row.count + ")" : "")
                                    color: Theme.c.text
                                    font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
                                    elide: Text.ElideRight
                                }
                            }
                        }
                        Text {
                            Layout.preferredWidth: page.statusWidth; visible: page.statusWidth > 0
                            leftPadding: 10
                            text: row.status
                            color: Theme.c.warning
                            font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                        }
                        HeatCell { Layout.preferredWidth: 96; Layout.fillHeight: true; text: row.cpuText; heat: row.cpuHeat }
                        HeatCell { Layout.preferredWidth: 112; Layout.fillHeight: true; text: row.memoryText; heat: row.memoryHeat }
                        HeatCell { Layout.preferredWidth: 98; Layout.fillHeight: true; text: row.diskText; heat: row.diskHeat }
                    }
                }
                MouseArea {
                    id: hover
                    anchors.fill: parent
                    anchors.leftMargin: 40
                    enabled: row.kind !== "header"
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onPressed: (m) => { page.selectedKey = row.key; list.currentIndex = row.index; list.forceActiveFocus() }
                    onClicked: (m) => { if (m.button === Qt.RightButton) menu.popup() }
                    onDoubleClicked: if (row.kind === "group" && row.count > 1) Tasks.toggle(row.key)
                }
            }

            Text {
                anchors.centerIn: parent
                visible: Tasks.processes.count === 0
                text: page.query ? "No processes match “" + page.query + "”" : "Reading processes…"
                color: Theme.c.textTertiary
                font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
            }
        }
    }

    function step(d) {
        let i = Tasks.processes.rowOf(selectedKey)
        for (let n = 0; n < Tasks.processes.count; ++n) {
            i = Math.max(0, Math.min(Tasks.processes.count - 1, i + d))
            const r = Tasks.processes.get(i)
            if (r.kind !== "header") { selectedKey = r.key; list.positionViewAtIndex(i, ListView.Contain); return }
            if (i === 0 || i === Tasks.processes.count - 1) return
        }
    }

    Menu2 {
        id: menu
        MenuItem2 {
            visible: page.selected.kind === "group" && page.selected.count > 1
            text: page.selected.expanded ? "Collapse" : "Expand"; iconName: "chev"
            onTriggered: Tasks.toggle(page.selectedKey)
        }
        MenuItem2 { text: "End task"; iconName: "endTask"; shortcutText: "Del"; onTriggered: page.end(page.selectedKey, false) }
        MenuItem2 { text: "End process tree"; iconName: "close"; onTriggered: page.end(page.selectedKey, true) }
        Sep {}
        Menu2 {
            title: "Priority"
            implicitWidth: 200
            Repeater {
                model: [["High", -10], ["Above normal", -5], ["Normal", 0], ["Below normal", 5], ["Low", 19]]
                MenuItem2 {
                    required property var modelData
                    text: modelData[0]; checkable: true
                    checked: page.selected.priority === modelData[0]
                    onTriggered: Tasks.setPriority(page.selectedKey, modelData[1])
                }
            }
        }
        MenuItem2 { text: "Open file location"; iconName: "folder"; enabled: (page.selected.exe || "") !== ""; onTriggered: Tasks.openLocation(page.selected.exe) }
    }
}
