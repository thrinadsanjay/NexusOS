import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusTasks.Backend

// systemd services, the system's or your own. Changing a system service asks for an
// administrator password (polkit); your own services don't.
Item {
    id: page
    property string query: ""
    property string selectedName: ""
    readonly property var selected: { Tasks.services.count; return selectedName ? Tasks.services.get(Tasks.services.rowOf(selectedName)) : ({}) }
    readonly property bool running: selected.active === "active" || selected.active === "activating"
    function matches(name, description) { const q = query.toLowerCase(); return !q || name.toLowerCase().includes(q) || description.toLowerCase().includes(q) }

    property Component actions: Component {
        RowLayout {
            spacing: 6
            Row {
                spacing: 2
                Button2 { text: "System"; flat: Tasks.serviceScope !== "system"; primary: Tasks.serviceScope === "system"; implicitHeight: 30; onClicked: Tasks.setServiceScope("system") }
                Button2 { text: "Mine"; flat: Tasks.serviceScope !== "user"; primary: Tasks.serviceScope === "user"; implicitHeight: 30; onClicked: Tasks.setServiceScope("user") }
            }
            Rectangle { implicitWidth: 1; implicitHeight: 22; color: Theme.c.border }
            IconButton { iconName: "play"; tip: "Start"; enabled: !!page.selected.name && !page.running; onClicked: Tasks.serviceAction(page.selectedName, "start") }
            IconButton { iconName: "stop"; tip: "Stop"; enabled: !!page.selected.name && page.running; onClicked: Tasks.serviceAction(page.selectedName, "stop") }
            IconButton { iconName: "refresh"; tip: "Restart"; enabled: !!page.selected.name && page.running; onClicked: Tasks.serviceAction(page.selectedName, "restart") }
        }
    }
    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 12; Layout.rightMargin: 12
            spacing: 0
            HeaderCell { Layout.preferredWidth: page.width * 0.28; text: "Name" }
            HeaderCell { Layout.preferredWidth: 80; alignRight: true; text: "PID" }
            HeaderCell { Layout.fillWidth: true; text: "Description" }
            HeaderCell { Layout.preferredWidth: 100; text: "Status" }
            HeaderCell { Layout.preferredWidth: 110; text: "Startup" }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.border }
        ListView {
            id: list
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true
            model: Tasks.services
            reuseItems: true
            B.ScrollBar.vertical: B.ScrollBar {}
            delegate: TableRow {
                id: r
                required property string name
                required property string description
                required property string status
                required property string startup
                required property int pid
                width: list.width
                implicitHeight: 34
                visible: page.matches(name, description)
                height: visible ? implicitHeight : 0
                selected: page.selectedName === r.name
                onPressed: page.selectedName = r.name
                onMenuRequested: menu.popup()
                CellText { Layout.preferredWidth: page.width * 0.28 - 12; text: r.name.replace(/\.service$/, "") }
                CellText { Layout.preferredWidth: 68; horizontalAlignment: Text.AlignRight; text: r.pid > 0 ? String(r.pid) : ""; color: Theme.c.textSecondary }
                CellText { Layout.fillWidth: true; Layout.leftMargin: 10; text: r.description; color: Theme.c.textSecondary }
                Row {
                    Layout.preferredWidth: 88
                    spacing: 6
                    Rectangle { width: 7; height: 7; radius: 4; anchors.verticalCenter: parent.verticalCenter
                                color: r.status === "Running" ? Theme.c.positive : r.status === "Failed" ? Theme.c.negative : Theme.c.textTertiary }
                    CellText { text: r.status; color: r.status === "Failed" ? Theme.c.negative : Theme.c.text }
                }
                CellText { Layout.preferredWidth: 98; text: r.startup; color: Theme.c.textSecondary }
            }
            Column {
                anchors.centerIn: parent
                visible: list.count === 0
                spacing: 6
                Icon { anchors.horizontalCenter: parent.horizontalCenter; name: Tasks.servicesError ? "warn" : "gear"; size: 36; color: Theme.c.textTertiary }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: Tasks.servicesError || "Reading services…"
                    color: Theme.c.textTertiary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
                }
            }
        }
    }
    Menu2 {
        id: menu
        MenuItem2 { text: "Start"; iconName: "play"; enabled: !page.running; onTriggered: Tasks.serviceAction(page.selectedName, "start") }
        MenuItem2 { text: "Stop"; iconName: "stop"; enabled: page.running; onTriggered: Tasks.serviceAction(page.selectedName, "stop") }
        MenuItem2 { text: "Restart"; iconName: "refresh"; enabled: page.running; onTriggered: Tasks.serviceAction(page.selectedName, "restart") }
        Sep {}
        MenuItem2 {
            text: "Start automatically"; checkable: true
            enabled: page.selected.canToggle === true
            checked: page.selected.state === "enabled"
            onTriggered: Tasks.serviceAction(page.selectedName, page.selected.state === "enabled" ? "disable" : "enable")
        }
    }
}
