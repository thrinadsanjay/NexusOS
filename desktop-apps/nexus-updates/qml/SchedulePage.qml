import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NexusSoftware
import NexusUpdates.Backend

Item {
    id: sched
    readonly property var auto: Updates.system.auto || ({})
    Flickable {
        id: flick
        anchors.fill: parent
        contentHeight: col.implicitHeight + 120
        clip: true
        ColumnLayout {
            id: col
            x: 40; y: 32
            width: Math.min(flick.width - 80, 860)
            spacing: 14
            Text { text: "Schedule"; color: Theme.c.text; font.pixelSize: 28; font.weight: Font.Bold }
            Text { text: "When updates are checked and installed"; color: Theme.c.textSecondary; font.pixelSize: 14; Layout.bottomMargin: 8 }
            Card {
                Layout.fillWidth: true; implicitHeight: c1.implicitHeight
                ColumnLayout {
                    id: c1
                    anchors.left: parent.left; anchors.right: parent.right; spacing: 0
                    SettingRow {
                        first: true
                        title: "Install security updates automatically"
                        detail: sched.auto.available
                                ? "Every day, with unattended-upgrades. The computer is never restarted automatically."
                                : "Needs the unattended-upgrades package."
                        checked: !!sched.auto.enabled
                        enabled: !!sched.auto.available && !Updates.job.running
                        onToggled: function(on) { Updates.setAutoUpdates(on) }
                    }
                    SettingRow {
                        title: "Tell me when updates are available"
                        detail: "A notification once a day. Nothing installs until you choose."
                        checked: Updates.prefs.notify
                        onToggled: function(on) { Updates.setPreference("notify", on) }
                    }
                }
            }
            Card {
                Layout.fillWidth: true; implicitHeight: c2.implicitHeight
                ColumnLayout {
                    id: c2
                    anchors.left: parent.left; anchors.right: parent.right; spacing: 0
                    SettingRow {
                        first: true; showToggle: false
                        title: Updates.system.offlinePrepared ? "Updates install at the next restart" : "Install system updates at the next restart"
                        detail: Updates.system.offline
                                ? "Downloads now and installs while the computer restarts, when no apps are running."
                                : "Needs PackageKit."
                        Button2 {
                            text: Updates.system.offlinePrepared ? "Prepared" : "Prepare"
                            iconName: "download"
                            enabled: !!Updates.system.offline && !Updates.system.offlinePrepared && !Updates.job.running
                            onClicked: Updates.requestOffline()
                        }
                    }
                    SettingRow {
                        showToggle: false
                        title: "Restart"
                        detail: Updates.system.reboot && Updates.system.reboot.required ? "A restart finishes installing updates." : "No restart is needed."
                        Button2 { text: "Restart now…"; enabled: !Updates.job.running; onClicked: upd.askRestart() }
                    }
                }
            }
        }
    }
}
