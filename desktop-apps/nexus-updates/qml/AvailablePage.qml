import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NexusSoftware
import NexusUpdates.Backend

Item {
    id: page
    readonly property var s: Updates.summary
    readonly property var rows: Updates.items.filter(function(i) { return upd.filter === "" || i.kind === upd.filter })
    readonly property var system: rows.filter(function(i) { return i.kind === "apt" })
    readonly property var others: rows.filter(function(i) { return i.kind !== "apt" })
    readonly property bool rebootPending: !!(Updates.system.reboot && Updates.system.reboot.required)

    Flickable {
        id: flick
        anchors.fill: parent
        contentHeight: col.implicitHeight + 120
        clip: true
        ScrollBar.vertical: ScrollBar { }
        ColumnLayout {
            id: col
            x: 40; y: 32
            width: flick.width - 80
            spacing: 14
            RowLayout {
                Layout.fillWidth: true; spacing: 12
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 4
                    Text { text: "Updates"; color: Theme.c.text; font.pixelSize: 28; font.weight: Font.Bold }
                    Text { text: Updates.checking ? "Checking…" : "Last checked " + Updates.lastChecked; color: Theme.c.textSecondary; font.pixelSize: 14 }
                }
                Item { Layout.fillWidth: true }
                Button2 { text: "Check now"; iconName: "refresh"; enabled: !Updates.checking && !Updates.job.running; onClicked: Updates.check() }
                Button2 {
                    primary: true; iconName: "download"
                    enabled: page.s.selected > 0 && !Updates.job.running && !Updates.checking
                    text: page.s.selected > 0 ? "Update " + page.s.selected + " selected" + (page.s.size ? " · " + page.s.size : "") : "Update"
                    onClicked: Updates.review()
                }
            }
            Rectangle {
                visible: page.rebootPending
                Layout.fillWidth: true; implicitHeight: 58; radius: Theme.radius
                color: Qt.rgba(Theme.c.warning.r, Theme.c.warning.g, Theme.c.warning.b, 0.10); border.color: Theme.c.warning
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 18; anchors.rightMargin: 12; spacing: 12
                    Icon { name: "reload"; size: 20; color: Theme.c.warning }
                    Text { Layout.fillWidth: true; text: "Restart to finish installing updates"; color: Theme.c.text; font.pixelSize: 14; font.weight: Font.DemiBold }
                    Button2 { text: "Restart now…"; onClicked: upd.askRestart() }
                }
            }
            RowLayout {
                visible: Updates.items.length > 0 && upd.filter === ""
                Layout.fillWidth: true; spacing: 14
                SummaryCard {
                    Layout.fillWidth: true; Layout.preferredWidth: 1
                    icon: "shield"; tint: page.s.security > 0 ? Theme.c.negative : Theme.c.positive; alert: page.s.security > 0
                    title: page.s.security > 0 ? page.s.security + " security update" + (page.s.security > 1 ? "s" : "") : "No security updates"
                    detail: page.s.security > 0 ? page.s.securityText + " · install today" : "Nothing urgent"
                }
                SummaryCard {
                    Layout.fillWidth: true; Layout.preferredWidth: 1
                    icon: "reload"; tint: page.s.restart ? Theme.c.warning : Theme.c.textSecondary
                    title: page.s.restart ? "Restart after" : "No restart needed"
                    detail: page.s.restart ? page.s.restartText + " · you choose when" : "Apps restart themselves"
                }
                SummaryCard {
                    Layout.fillWidth: true; Layout.preferredWidth: 1
                    icon: "history"; tint: page.s.snapshot ? Theme.c.accent : Theme.c.textSecondary
                    title: page.s.snapshot ? "Snapshot first" : (Updates.system.snapshotTool ? "No snapshot needed" : "No snapshots")
                    detail: page.s.snapshot ? page.s.snapshotText : (Updates.system.snapshotTool ? "Small upgrade" : "Set up Timeshift or Snapper")
                }
            }
            Repeater {
                model: Updates.problems
                RowLayout {
                    required property string modelData
                    Layout.fillWidth: true; spacing: 8
                    Icon { name: "warn"; size: 15; color: Theme.c.warning }
                    Text { Layout.fillWidth: true; text: modelData; color: Theme.c.warning; font.pixelSize: 13; wrapMode: Text.WordWrap }
                }
            }
            ColumnLayout {
                visible: Updates.items.length === 0 && !Updates.checking
                Layout.fillWidth: true; Layout.topMargin: 60; spacing: 10
                Rectangle { Layout.alignment: Qt.AlignHCenter; width: 72; height: 72; radius: 36; color: Qt.rgba(Theme.c.positive.r, Theme.c.positive.g, Theme.c.positive.b, 0.15)
                    Icon { anchors.centerIn: parent; name: "check"; size: 34; color: Theme.c.positive } }
                Text { Layout.alignment: Qt.AlignHCenter; text: "Everything is up to date"; color: Theme.c.text; font.pixelSize: 20; font.weight: Font.Bold }
                Text { Layout.alignment: Qt.AlignHCenter; text: Updates.listsAge ? "Package lists from " + Updates.listsAge : ""; color: Theme.c.textSecondary; font.pixelSize: 13 }
                Button2 { Layout.alignment: Qt.AlignHCenter; text: "Refresh package lists"; iconName: "download"; enabled: !Updates.job.running; onClicked: Updates.refreshLists() }
            }
            RowLayout {
                visible: page.system.length > 0
                Layout.fillWidth: true; Layout.topMargin: 6
                Text { Layout.fillWidth: true; text: "SYSTEM · APT"; color: Theme.c.textSecondary; font.pixelSize: 12; font.weight: Font.Bold; font.letterSpacing: 1.2 }
                Text { text: "Select all"; color: Theme.c.accent; font.pixelSize: 12; visible: page.rows.some(function(r) { return !r.selected })
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: Updates.selectAll(true) } }
            }
            Repeater { model: page.system; UpdateRow { Layout.fillWidth: true } }
            Text {
                visible: page.others.length > 0
                Layout.topMargin: 6
                text: "APPS, FIRMWARE AND NEXUS APPLICATIONS"; color: Theme.c.textSecondary; font.pixelSize: 12; font.weight: Font.Bold; font.letterSpacing: 1.2
            }
            Repeater { model: page.others; UpdateRow { Layout.fillWidth: true } }
            RowLayout {
                visible: Updates.items.length > 0
                Layout.topMargin: 4; spacing: 8
                Icon { name: "info"; size: 14 }
                Text { text: "NexusOS never restarts without asking. System updates ask for your password once."; color: Theme.c.textSecondary; font.pixelSize: 13 }
            }
        }
    }
    BusyIndicator { anchors.centerIn: parent; running: Updates.checking && Updates.items.length === 0; visible: running }
}
