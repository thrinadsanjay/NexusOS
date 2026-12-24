import QtQuick
import QtQuick.Layouts
import NexusSoftware
import NexusSoftware.Backend

ListPage {
    title: "Sources"
    subtitle: "Where apps come from. APT is always on; nothing else is added without you turning it on here."
    component SourceCard: Card {
        id: sc
        property string name: ""
        property string detail: ""
        property string iconName: "pkg"
        property color tint: Theme.c.accent
        property bool on: false
        property bool fixed: false
        property string note: ""
        signal toggled(bool on)
        Layout.fillWidth: true
        implicitHeight: 76
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 18; spacing: 14
            Rectangle { implicitWidth: 42; implicitHeight: 42; radius: 11; color: Qt.rgba(sc.tint.r, sc.tint.g, sc.tint.b, 0.15); Icon { anchors.centerIn: parent; name: sc.iconName; size: 22; color: sc.tint } }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 2
                Text { text: sc.name; color: Theme.c.text; font.pixelSize: 15; font.weight: Font.DemiBold }
                Text { Layout.fillWidth: true; text: sc.detail; color: Theme.c.textSecondary; font.pixelSize: 13; wrapMode: Text.WordWrap }
            }
            Text { visible: sc.note !== ""; text: sc.note; color: Theme.c.textSecondary; font.pixelSize: 12 }
            Chip { visible: sc.fixed; text: "Always on"; tint: Theme.c.positive }
            Toggle { visible: !sc.fixed; checked: sc.on; enabled: !Software.job.running; onToggled: function(on) { sc.toggled(on) } }
        }
    }
    SourceCard { name: "APT · Ubuntu"; iconName: "pkg"; fixed: true; detail: "System packages from the Ubuntu archive. Security fixes arrive with your system updates." }
    SourceCard { name: "NexusOS repository"; iconName: "shield"; tint: Theme.c.blue; fixed: true; detail: "NexusOS apps (Nexus Browser, Nexus Media, …), signed with the NexusOS archive key." }
    SourceCard {
        name: "Flathub"; iconName: "pkg"; tint: Theme.c.violet
        on: Software.sources.flathub.enabled
        note: Software.sources.flathub.available ? "" : "Installs Flatpak first"
        detail: "Sandboxed apps from flathub.org, installed for you only. Updates separately from the system."
        onToggled: function(on) { Software.setSource("flathub", on) }
    }
    SourceCard {
        name: "Snap Store"; iconName: "pkg"; tint: Theme.c.warning
        on: Software.sources.snap.enabled
        note: Software.sources.snap.available ? "" : "Installs snapd first"
        detail: "Apps from snapcraft.io. snapd refreshes them automatically."
        onToggled: function(on) { Software.setSource("snap", on) }
    }
    SourceCard {
        name: "Nexus Applications"; iconName: "apps"; tint: Theme.c.positive
        on: Software.prefs.nexus_apps
        detail: "Self-hosted container apps managed by the Command Center."
        onToggled: function(on) { Software.setPreference("nexus_apps", on) }
    }
    Text { text: "PRIVACY"; color: Theme.c.textTertiary; font.pixelSize: 11; font.weight: Font.Bold; font.letterSpacing: 1; Layout.topMargin: 18 }
    SourceCard {
        name: "Screenshots and ratings"; iconName: "star"; tint: Theme.c.warning
        on: Software.prefs.online_extras
        detail: "Loads screenshots from the app's website and anonymous star counts from the Open Desktop Ratings Service."
        onToggled: function(on) { Software.setPreference("online_extras", on) }
    }
    RowLayout {
        Layout.topMargin: 10; spacing: 8
        Icon { name: "info"; size: 15 }
        Text { text: "Nexus Software never adds other repositories or PPAs."; color: Theme.c.textSecondary; font.pixelSize: 13 }
    }
}
