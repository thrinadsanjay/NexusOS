import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusTasks.Backend

// Apps that start when you sign in (XDG autostart). Turning one off only affects you.
Item {
    id: page
    property string query: ""
    property string selectedId: ""
    readonly property var selected: { Tasks.startupApps.count; return selectedId ? Tasks.startupApps.get(Tasks.startupApps.rowOf(selectedId)) : ({}) }
    function matches(name, command) { const q = query.toLowerCase(); return !q || name.toLowerCase().includes(q) || command.toLowerCase().includes(q) }

    property Component actions: Component {
        RowLayout {
            spacing: 6
            Button2 {
                enabled: page.selected.id !== undefined
                text: page.selected.isEnabled === false ? "Enable" : "Disable"
                onClicked: Tasks.setStartup(page.selectedId, !page.selected.isEnabled)
            }
        }
    }
    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 12; Layout.rightMargin: 12
            spacing: 0
            HeaderCell { Layout.fillWidth: true; text: "Name" }
            HeaderCell { Layout.preferredWidth: page.width * 0.36; text: "Command" }
            HeaderCell { Layout.preferredWidth: 110; text: "Applies to" }
            HeaderCell { Layout.preferredWidth: 120; text: "Status" }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.border }
        ListView {
            id: list
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true
            model: Tasks.startupApps
            B.ScrollBar.vertical: B.ScrollBar {}
            delegate: TableRow {
                id: r
                required property string id
                required property string name
                required property string icon
                required property string command
                required property bool isEnabled
                required property bool system
                width: list.width
                visible: page.matches(name, command)
                height: visible ? implicitHeight : 0
                selected: page.selectedId === r.id
                onPressed: page.selectedId = r.id
                onMenuRequested: menu.popup()
                Image { Layout.preferredWidth: 20; Layout.preferredHeight: 20; sourceSize: Qt.size(40, 40); source: "image://appicon/" + encodeURIComponent(r.icon + "|" + r.name); asynchronous: true }
                CellText { Layout.fillWidth: true; text: r.name }
                CellText { Layout.preferredWidth: page.width * 0.36 - 12; text: r.command; color: Theme.c.textSecondary; font.pixelSize: Theme.fontSmall }
                CellText { Layout.preferredWidth: 98; text: r.system ? "Everyone" : "You"; color: Theme.c.textSecondary }
                Toggle { checked: r.isEnabled; onToggled: (on) => Tasks.setStartup(r.id, on) }
                CellText { Layout.preferredWidth: 62; text: r.isEnabled ? "Enabled" : "Disabled"; color: r.isEnabled ? Theme.c.text : Theme.c.textTertiary }
            }
            Text {
                anchors.centerIn: parent
                visible: list.count === 0
                text: "No apps start when you sign in"
                color: Theme.c.textTertiary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
            }
        }
    }
    Menu2 {
        id: menu
        MenuItem2 { text: page.selected.isEnabled ? "Disable" : "Enable"; onTriggered: Tasks.setStartup(page.selectedId, !page.selected.isEnabled) }
        MenuItem2 { text: "Remove"; iconName: "trash"; danger: true; visible: page.selected.removable === true
                    onTriggered: confirm.ask("Remove " + page.selected.name + " from startup?", "", "Remove", () => Tasks.removeStartup(page.selectedId)) }
    }
}
