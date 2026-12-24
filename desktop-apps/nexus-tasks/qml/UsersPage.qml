import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusTasks.Backend

// Signed-in users and what their processes use. Signing out someone else asks for an
// administrator password (polkit).
Item {
    id: page
    property string selectedKey: ""
    readonly property var selected: { Tasks.users.count; Tasks.perf; return selectedKey ? Tasks.users.get(Tasks.users.rowOf(selectedKey)) : ({}) }
    function signOut(row) {
        confirm.ask(row.me ? "Sign out?" : "Sign out " + row.fullName + "?",
                    "Unsaved work in " + (row.me ? "your" : "their") + " apps is lost.", "Sign out", () => Tasks.signOut(row.sessionIds))
    }
    property Component actions: Component {
        Button2 { text: "Sign out"; enabled: (page.selected.sessionIds || []).length > 0; onClicked: page.signOut(page.selected) }
    }
    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 12; Layout.rightMargin: 12
            spacing: 0
            HeaderCell { Layout.fillWidth: true; text: "User" }
            HeaderCell { Layout.preferredWidth: 220; text: "Status" }
            HeaderCell { Layout.preferredWidth: 90; alignRight: true; text: "CPU" }
            HeaderCell { Layout.preferredWidth: 110; alignRight: true; text: "Memory" }
            HeaderCell { Layout.preferredWidth: 100; alignRight: true; text: "Disk" }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.border }
        ListView {
            id: list
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true
            model: Tasks.users
            B.ScrollBar.vertical: B.ScrollBar {}
            delegate: TableRow {
                id: r
                required property string key
                required property string name
                required property string fullName
                required property int count
                required property string sessions
                required property string cpuText
                required property string memoryText
                required property string diskText
                required property real cpuHeat
                required property real memoryHeat
                required property real diskHeat
                required property bool me
                width: list.width
                implicitHeight: 50
                selected: page.selectedKey === r.key
                onPressed: page.selectedKey = r.key
                onMenuRequested: if ((page.selected.sessionIds || []).length) menu.popup()
                Rectangle {
                    implicitWidth: 30; implicitHeight: 30; radius: 15
                    color: r.me ? Theme.c.accent : Theme.c.surfaceElevated
                    Text { anchors.centerIn: parent; text: (r.fullName || "?")[0].toUpperCase(); color: r.me ? Theme.c.textOnAccent : Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.DemiBold }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    CellText { Layout.fillWidth: true; text: r.fullName + (r.me ? " (you)" : "") }
                    CellText { Layout.fillWidth: true; text: r.name + " · " + r.count + (r.count === 1 ? " process" : " processes"); color: Theme.c.textSecondary; font.pixelSize: Theme.fontSmall }
                }
                CellText { Layout.preferredWidth: 208; text: r.sessions || "—"; color: Theme.c.textSecondary }
                HeatCell { Layout.preferredWidth: 90; Layout.fillHeight: true; text: r.cpuText; heat: r.cpuHeat }
                HeatCell { Layout.preferredWidth: 110; Layout.fillHeight: true; text: r.memoryText; heat: r.memoryHeat }
                HeatCell { Layout.preferredWidth: 88; Layout.fillHeight: true; text: r.diskText; heat: r.diskHeat }
            }
        }
        Label2 {
            visible: Tasks.sessionsError !== ""
            Layout.fillWidth: true
            Layout.margins: 22
            text: "Sign-in sessions aren't available: " + Tasks.sessionsError
            color: Theme.c.textTertiary
        }
    }
    Menu2 {
        id: menu
        MenuItem2 { text: "Sign out"; iconName: "external"; onTriggered: page.signOut(page.selected) }
    }
}
