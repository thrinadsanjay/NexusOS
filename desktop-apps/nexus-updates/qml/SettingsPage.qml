import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NexusSoftware
import NexusUpdates.Backend

Item {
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
            Text { text: "Settings"; color: Theme.c.text; font.pixelSize: 28; font.weight: Font.Bold }
            Text { text: "SOURCES"; Layout.topMargin: 10; color: Theme.c.textSecondary; font.pixelSize: 12; font.weight: Font.Bold; font.letterSpacing: 1.2 }
            Card {
                Layout.fillWidth: true; implicitHeight: s1.implicitHeight
                ColumnLayout {
                    id: s1
                    anchors.left: parent.left; anchors.right: parent.right; spacing: 0
                    SettingRow { first: true; title: "APT"; detail: "Ubuntu and the NexusOS repository. Always on."; showToggle: false
                        Chip { text: "On"; tint: Theme.c.positive } }
                    SettingRow { title: "Flatpak"; detail: "Your Flathub apps"; checked: Updates.prefs.flatpak; onToggled: function(on) { Updates.setPreference("flatpak", on) } }
                    SettingRow { title: "Snap"; detail: "Snap Store apps"; checked: Updates.prefs.snap; onToggled: function(on) { Updates.setPreference("snap", on) } }
                    SettingRow { title: "Firmware"; detail: "Device firmware from LVFS, through fwupd"; checked: Updates.prefs.firmware; onToggled: function(on) { Updates.setPreference("firmware", on) } }
                    SettingRow { title: "Nexus Applications"; detail: "New releases of the applications installed from the Command Center"; checked: Updates.prefs.nexus_apps; onToggled: function(on) { Updates.setPreference("nexus_apps", on) } }
                }
            }
            Text { text: "SAFETY"; Layout.topMargin: 10; color: Theme.c.textSecondary; font.pixelSize: 12; font.weight: Font.Bold; font.letterSpacing: 1.2 }
            Card {
                Layout.fillWidth: true; implicitHeight: s2.implicitHeight
                ColumnLayout {
                    id: s2
                    anchors.left: parent.left; anchors.right: parent.right; spacing: 0
                    SettingRow {
                        first: true
                        title: "Snapshot before large upgrades"
                        detail: Updates.system.snapshotTool
                                ? "With " + (Updates.system.snapshotTool === "snapper" ? "Snapper (Btrfs)" : "Timeshift") + ", before a new kernel or more than this many packages"
                                : "No snapshot tool is set up. Install Timeshift, or Snapper on Btrfs."
                        checked: Updates.prefs.snapshot
                        enabled: !!Updates.system.snapshotTool
                        onToggled: function(on) { Updates.setPreference("snapshot", on) }
                        Row {
                            readonly property int value: Updates.prefs.snapshot_threshold
                            enabled: Updates.prefs.snapshot && !!Updates.system.snapshotTool
                            opacity: enabled ? 1 : 0.5
                            spacing: 2
                            IconButton { iconName: "minus"; tip: "Fewer"; iconSize: 16; onClicked: Updates.setPreference("snapshot_threshold", Math.max(1, parent.value - 5)) }
                            Text { width: 44; height: 32; text: parent.value; color: Theme.c.text; font.pixelSize: 14; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            IconButton { iconName: "plus"; tip: "More"; iconSize: 16; onClicked: Updates.setPreference("snapshot_threshold", Math.min(500, parent.value + 5)) }
                        }
                    }
                }
            }
        }
    }
}
