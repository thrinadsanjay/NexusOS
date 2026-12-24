import QtQuick
import QtQuick.Layouts
import NexusSoftware
import NexusSoftware.Backend

Item {
    id: page
    readonly property var banner: Software.featured.length ? Software.featured[0] : null
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 24; anchors.leftMargin: 28; spacing: 0
        PageHeader { Layout.fillWidth: true }
        Rectangle {
            visible: page.banner !== null
            Layout.fillWidth: true; Layout.topMargin: 20
            implicitHeight: 180; radius: 16
            border.color: Theme.dark ? "#2f6a6c" : Theme.c.border
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: Theme.c.backgroundSecondary }
                GradientStop { position: 0.6; color: Theme.c.surface }
                GradientStop { position: 1; color: Theme.dark ? "#1B2A44" : "#E4ECF8" }
            }
            RowLayout {
                anchors.fill: parent; anchors.margins: 28; spacing: 28
                Rectangle {
                    implicitWidth: 96; implicitHeight: 96; radius: 24; color: Theme.c.chrome
                    AppIcon { anchors.centerIn: parent; size: 72; source: page.banner ? page.banner.icon : ""; iconName: page.banner ? page.banner.iconName : ""; name: page.banner ? page.banner.name : "" }
                }
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 8
                    Chip { text: "Editor's pick"; tint: Theme.c.accent }
                    Text { text: page.banner ? page.banner.name : ""; color: Theme.c.text; font.pixelSize: 28; font.weight: Font.Bold }
                    Text { Layout.fillWidth: true; text: page.banner ? page.banner.summary : ""; color: Theme.c.textSecondary; font.pixelSize: 14; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight }
                }
                Button2 { primary: true; implicitHeight: 40; iconName: page.banner && page.banner.installed ? "external" : "download"; text: page.banner && page.banner.installed ? "Open" : "Install"
                    onClicked: page.banner.installed ? Software.launch(page.banner.key) : win.install(page.banner) }
            }
            MouseArea { anchors.fill: parent; z: -1; cursorShape: Qt.PointingHandCursor; onClicked: win.openApp(page.banner.key) }
        }
        RowLayout {
            Layout.fillWidth: true; Layout.topMargin: 24; Layout.bottomMargin: 12
            Text { text: "Popular on NexusOS"; color: Theme.c.text; font.pixelSize: Theme.fontTitle; font.weight: Font.Bold; Layout.fillWidth: true }
            Text {
                text: "See all"; color: Theme.c.accent; font.weight: Font.DemiBold; font.pixelSize: 13
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { Software.showCategory(""); win.go("results") } }
            }
        }
        AppGrid { Layout.fillWidth: true; Layout.fillHeight: true; model: Software.featured.slice(1) }
        Text {
            visible: !Software.loading && Software.featured.length === 0
            Layout.fillWidth: true; Layout.fillHeight: true
            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
            color: Theme.c.textSecondary; wrapMode: Text.WordWrap
            text: "No application catalogue yet.\nRefresh the package lists in Nexus Updates, then reopen Nexus Software."
        }
        BusyText { visible: Software.loading && Software.featured.length === 0 }
    }
}
