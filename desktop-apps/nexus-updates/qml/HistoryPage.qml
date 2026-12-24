import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NexusSoftware
import NexusUpdates.Backend

Item {
    id: page
    property string source: ""
    readonly property var rows: Updates.history.filter(function(r) { return source === "" || r.kind === source })
    readonly property var days: {
        var out = [], seen = {}
        for (var i = 0; i < rows.length; i++) {
            var d = rows[i].day
            if (!(d in seen)) { seen[d] = out.length; out.push({ day: d, rows: [] }) }
            out[seen[d]].rows.push(rows[i])
        }
        return out
    }
    function tint(r) {
        return r.status === "failed" ? Theme.c.warning : r.title.indexOf("Security") === 0 ? Theme.c.negative
             : r.kind === "flatpak" || r.kind === "rollback" ? Theme.c.violet : r.kind === "snap" ? Theme.c.warning
             : r.kind === "nexus" ? Theme.c.blue : r.kind === "fwupd" ? Theme.c.warning : Theme.c.accent
    }
    function glyph(r) {
        return r.status === "failed" ? "close" : r.title.indexOf("Security") === 0 ? "shield" : r.kind === "nexus" ? "server"
             : r.kind === "fwupd" ? "desk" : r.kind === "snapshot" ? "history" : "pkg"
    }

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
            spacing: 12
            RowLayout {
                Layout.fillWidth: true
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 4
                    Text { text: "History"; color: Theme.c.text; font.pixelSize: 28; font.weight: Font.Bold }
                    Text { text: "Every update, who started it, and how to undo it"; color: Theme.c.textSecondary; font.pixelSize: 14 }
                }
                Item { Layout.fillWidth: true }
                Row {
                    spacing: 6
                    Repeater {
                        model: [["", "All"], ["apt", "APT"], ["flatpak", "Flatpak"], ["snap", "Snap"], ["fwupd", "Firmware"], ["nexus", "Nexus Apps"], ["snapshot", "Snapshots"]]
                        Pill { required property var modelData; text: modelData[1]; on: page.source === modelData[0]; onClicked: page.source = modelData[0] }
                    }
                }
                IconButton { iconName: "refresh"; tip: "Reload"; onClicked: Updates.loadHistory() }
            }
            Text { visible: page.rows.length === 0; Layout.topMargin: 40; Layout.alignment: Qt.AlignHCenter; text: "No updates recorded yet"; color: Theme.c.textSecondary; font.pixelSize: 15 }
            Repeater {
                model: page.days
                ColumnLayout {
                    required property var modelData
                    Layout.fillWidth: true; spacing: 8
                    Text { Layout.topMargin: 6; text: modelData.day.toUpperCase(); color: Theme.c.textSecondary; font.pixelSize: 12; font.weight: Font.Bold; font.letterSpacing: 1.2 }
                    Card {
                        Layout.fillWidth: true
                        implicitHeight: list.implicitHeight
                        ColumnLayout {
                            id: list
                            anchors.left: parent.left; anchors.right: parent.right
                            spacing: 0
                            Repeater {
                                model: modelData.rows
                                Item {
                                    required property var modelData
                                    required property int index
                                    Layout.fillWidth: true; implicitHeight: 66
                                    Rectangle { visible: index > 0; anchors.top: parent.top; width: parent.width; height: 1; color: Theme.c.border }
                                    RowLayout {
                                        anchors.fill: parent; anchors.leftMargin: 18; anchors.rightMargin: 18; spacing: 14
                                        Rectangle { width: 36; height: 36; radius: 9; readonly property color t: page.tint(modelData); color: Qt.rgba(t.r, t.g, t.b, 0.16)
                                            Icon { anchors.centerIn: parent; name: page.glyph(modelData); size: 18; color: parent.t } }
                                        ColumnLayout {
                                            Layout.fillWidth: true; spacing: 2
                                            Text { Layout.fillWidth: true; text: modelData.title; color: Theme.c.text; font.pixelSize: 14; font.weight: Font.DemiBold; elide: Text.ElideRight }
                                            Text { Layout.fillWidth: true; text: modelData.status === "failed" ? "Failed · " + (modelData.error || modelData.detail) : modelData.detail
                                                   color: Theme.c.textSecondary; font.pixelSize: 12; elide: Text.ElideRight }
                                        }
                                        Text { text: modelData.clock; color: Theme.c.textSecondary; font.pixelSize: 13; Layout.preferredWidth: 60 }
                                        Item {
                                            Layout.preferredWidth: 170; implicitHeight: 32
                                            Button2 { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                                                visible: !!modelData.undo.label; text: modelData.undo.label || ""; iconName: "history"
                                                enabled: !Updates.job.running; onClicked: Updates.requestUndo(modelData.key) }
                                            Chip { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                                                visible: !modelData.undo.label
                                                text: modelData.status === "failed" ? "Failed" : modelData.status === "restart" ? "At restart" : "Installed"
                                                tint: modelData.status === "failed" ? Theme.c.warning : Theme.c.positive }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            Card {
                Layout.fillWidth: true; Layout.topMargin: 10; implicitHeight: 74
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 18; anchors.rightMargin: 16; spacing: 14
                    Icon { name: "history"; size: 22; color: Theme.c.accent }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 2
                        Text { text: "Snapshots"; color: Theme.c.text; font.pixelSize: 14; font.weight: Font.DemiBold }
                        Text {
                            Layout.fillWidth: true; elide: Text.ElideRight; color: Theme.c.textSecondary; font.pixelSize: 12
                            text: Updates.system.snapshotTool
                                  ? (Updates.system.snapshotTool === "snapper" ? "Btrfs (Snapper)" : "Timeshift") + " · taken before APT upgrades of more than "
                                    + Updates.prefs.snapshot_threshold + " packages or a new kernel"
                                  : "No snapshot tool is set up. Install Timeshift, or Snapper on Btrfs."
                        }
                    }
                    Button2 { visible: !!Updates.system.snapshotViewer; text: "Manage"; onClicked: Updates.openSnapshots() }
                }
            }
        }
    }
}
