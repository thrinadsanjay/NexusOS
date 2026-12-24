import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NexusSoftware
import NexusSoftware.Backend

Item {
    id: page
    readonly property var app: Software.page
    readonly property var sources: app.sourceList || []
    property string chosen: ""
    readonly property var selected: {
        var pick = sources.find(function(s) { return s.kind === chosen })
        return pick || sources.find(function(s) { return s.installedVersion }) || sources.find(function(s) { return s.enabled !== false }) || sources[0] || null
    }
    readonly property var installedSource: sources.find(function(s) { return s.installedVersion }) || null
    readonly property var perms: app.permissions ? (app.permissions[selected ? selected.kind : ""] || []) : []
    onAppChanged: if (!app.key || (selected && chosen && !sources.find(function(s) { return s.kind === chosen }))) chosen = ""

    function sourceLabel(s) { return Theme.sourceName(s.kind, s.origin) + (s.kind === "apt" ? " · " + (s.origin || "Ubuntu") : "") }

    Flickable {
        anchors.fill: parent
        contentHeight: Math.max(body.implicitHeight + 48, height)
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        RowLayout {
            id: body
            x: 28; y: 24
            width: parent.width - 56
            spacing: 24
            ColumnLayout {
                Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; spacing: 0
                Item {
                    implicitWidth: crumb.implicitWidth; implicitHeight: crumb.implicitHeight
                    Row {
                        id: crumb
                        spacing: 6
                        Icon { name: "back"; size: 14; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: "Back"; color: Theme.c.textSecondary; font.pixelSize: 13 }
                        Text { text: page.app.categoryName ? "·  " + page.app.categoryName : ""; color: Theme.c.textSecondary; font.pixelSize: 13 }
                    }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: win.go(win.backView) }
                }
                RowLayout {
                    Layout.topMargin: 16; Layout.fillWidth: true; spacing: 18
                    AppIcon { size: 88; source: page.app.icon || ""; iconName: page.app.iconName || ""; name: page.app.name || ""; Layout.alignment: Qt.AlignTop }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 6
                        Text { text: page.app.name || ""; color: Theme.c.text; font.pixelSize: 28; font.weight: Font.Bold }
                        Text { Layout.fillWidth: true; text: [page.app.summary, page.app.developer].filter(Boolean).join(" · "); color: Theme.c.textSecondary; font.pixelSize: 14; elide: Text.ElideRight }
                        Flow {
                            Layout.fillWidth: true; spacing: 10
                            Stars { value: page.app.stars || 0; count: page.app.ratings || 0; showCount: true }
                            Chip { visible: !!page.app.categoryName; text: page.app.categoryName || "" }
                            Chip { visible: !!page.app.license; text: page.app.license || "" }
                        }
                    }
                    ColumnLayout {
                        Layout.alignment: Qt.AlignTop; spacing: 8
                        Button2 {
                            visible: !page.installedSource
                            primary: true; implicitHeight: 40; iconName: "download"
                            enabled: page.selected !== null && page.selected.enabled !== false && !Software.job.running
                            text: page.selected ? "Install · " + Theme.sourceName(page.selected.kind, page.selected.origin) : "Install"
                            onClicked: Software.requestInstall(page.app.key, page.selected.kind)
                        }
                        RowLayout {
                            visible: page.installedSource !== null
                            spacing: 8
                            Button2 { primary: true; implicitHeight: 40; iconName: "external"; text: "Open"; onClicked: Software.launch(page.app.key) }
                            Button2 { implicitHeight: 40; iconName: "trash"; text: "Remove"; enabled: !Software.job.running
                                onClicked: Software.requestRemove(page.app.key, page.installedSource.kind) }
                        }
                    }
                }
                ListView {
                    id: shots
                    visible: count > 0
                    Layout.fillWidth: true; Layout.topMargin: 22
                    implicitHeight: 170
                    orientation: ListView.Horizontal; spacing: 14; clip: true
                    model: page.app.screenshots || []
                    delegate: Rectangle {
                        required property string modelData
                        width: 272; height: 170; radius: 12; color: Theme.c.surface; border.color: Theme.c.border; clip: true
                        Image { anchors.fill: parent; anchors.margins: 1; source: modelData; fillMode: Image.PreserveAspectCrop; asynchronous: true; sourceSize.width: 544 }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { viewer.source = modelData; viewer.open() } }
                    }
                }
                Text { text: "About"; color: Theme.c.text; font.pixelSize: Theme.fontTitle; font.weight: Font.Bold; Layout.topMargin: 22; Layout.bottomMargin: 8 }
                Text {
                    Layout.fillWidth: true
                    text: page.app.description || page.app.summary || ""
                    color: Theme.c.textSecondary; font.pixelSize: 14; lineHeight: 1.35; wrapMode: Text.WordWrap
                }
                Text {
                    visible: !!page.app.homepage
                    Layout.topMargin: 10
                    text: "Website ↗"; color: Theme.c.accent; font.pixelSize: 13; font.weight: Font.DemiBold
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: Qt.openUrlExternally(page.app.homepage) }
                }
                RowLayout {
                    Layout.fillWidth: true; Layout.topMargin: 22; spacing: 12
                    StatCard { label: "Install size"; value: page.selected && page.selected.size ? page.selected.size : "—"; note: page.selected && page.selected.download ? "Download " + page.selected.download : "" }
                    StatCard { label: "Rating"; value: page.app.stars ? page.app.stars.toFixed(1) + " / 5" : "No ratings"; note: "Open Desktop Ratings" }
                    StatCard { label: "Updates"; value: page.selected ? ({ apt: "With system", flatpak: "Separately", snap: "Automatic" })[page.selected.kind] : ""; note: page.selected && page.selected.kind === "apt" ? "Security fixes from Ubuntu" : "" }
                }
            }
            ColumnLayout {
                Layout.preferredWidth: 400; Layout.maximumWidth: 400; Layout.alignment: Qt.AlignTop; spacing: 10
                Text { text: "Install from"; color: Theme.c.text; font.pixelSize: Theme.fontTitle; font.weight: Font.Bold; Layout.topMargin: 30 }
                Text { text: page.sources.length > 1 ? "Same app, different sources" : "Available from one source"; color: Theme.c.textSecondary; font.pixelSize: 12; Layout.bottomMargin: 4 }
                Repeater {
                    model: page.sources
                    SourceRow {
                        required property var modelData
                        Layout.fillWidth: true
                        source: modelData
                        selected: page.selected !== null && page.selected.kind === modelData.kind
                        onPicked: page.chosen = modelData.kind
                    }
                }
                Card {
                    visible: page.perms.length > 0
                    Layout.fillWidth: true; Layout.topMargin: 6
                    implicitHeight: permCol.implicitHeight + 32
                    ColumnLayout {
                        id: permCol
                        anchors.fill: parent; anchors.margins: 16; spacing: 10
                        Text { text: (page.selected && page.selected.kind === "snap" ? "Snap" : "Flatpak") + " permissions"; color: Theme.c.text; font.weight: Font.DemiBold; font.pixelSize: 14 }
                        Repeater {
                            model: page.perms
                            RowLayout {
                                required property var modelData
                                Layout.fillWidth: true; spacing: 10
                                Icon { size: 15; name: ({ files: "folder", display: "desk", network: "globe2", devices: "usb", sound: "sound", dbus: "bus" })[modelData.kind] || "lock" }
                                Text { Layout.fillWidth: true; text: modelData.label; color: Theme.c.text; font.pixelSize: 13; elide: Text.ElideRight }
                                Chip { text: modelData.value; tint: modelData.risk === "high" ? Theme.c.warning : (modelData.value === "None" || modelData.value === "Not connected" ? Theme.c.textSecondary : Theme.c.text) }
                            }
                        }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true; Layout.topMargin: 4; spacing: 6
                    Icon { name: "lock"; size: 13; Layout.alignment: Qt.AlignTop }
                    Text {
                        Layout.fillWidth: true; wrapMode: Text.WordWrap; color: Theme.c.textSecondary; font.pixelSize: 12
                        text: "Nothing is installed until you confirm. The confirmation lists every package that is added or removed."
                    }
                }
            }
        }
    }
    Popup {
        id: viewer
        property alias source: big.source
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: parent.width * 0.85; height: parent.height * 0.85
        modal: true
        background: Rectangle { color: Theme.c.popup; radius: 14; border.color: Theme.c.border }
        Image { id: big; anchors.fill: parent; anchors.margins: 12; fillMode: Image.PreserveAspectFit; asynchronous: true }
        MouseArea { anchors.fill: parent; onClicked: viewer.close() }
    }
}
