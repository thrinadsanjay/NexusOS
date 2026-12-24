import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NexusSoftware
import NexusUpdates.Backend

// One confirmation before anything changes: every APT package and every other update listed.
Popup {
    id: dlg
    readonly property var plan: Updates.plan
    readonly property var changes: plan.changes || []
    readonly property var others: plan.others || []
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(600, parent.width - 80)
    height: Math.min(col.implicitHeight + 48, parent.height - 80)
    modal: true
    visible: !!plan.title
    closePolicy: Popup.CloseOnEscape
    onClosed: if (plan.title) Updates.dismissPlan()
    background: Rectangle { color: Theme.c.popup; radius: 16; border.color: Theme.c.border }
    Overlay.modal: Rectangle { color: "#99000000" }

    function verb(a) { return ({ install: "New", upgrade: "Upgrade", remove: "Remove", purge: "Remove + settings", reinstall: "Reinstall" })[a] || a }
    function tint(a) { return a === "remove" || a === "purge" ? Theme.c.negative : a === "upgrade" ? Theme.c.blue : Theme.c.positive }
    function kindName(k) { return ({ flatpak: "Flatpak", snap: "Snap", fwupd: "Firmware", nexus: "Nexus App" })[k] || k }

    ColumnLayout {
        id: col
        anchors.fill: parent; anchors.margins: 24
        spacing: 12
        Text { text: dlg.plan.title || ""; color: Theme.c.text; font.pixelSize: 19; font.weight: Font.Bold; Layout.fillWidth: true; wrapMode: Text.WordWrap }
        Rectangle {
            visible: dlg.changes.length + dlg.others.length > 0
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(list.contentHeight + 12, 260)
            radius: 10; color: Theme.c.field; border.color: Theme.c.border
            ListView {
                id: list
                anchors.fill: parent; anchors.margins: 6
                clip: true
                model: dlg.changes.map(function(c) { return { label: dlg.verb(c.action), tint: dlg.tint(c.action), name: c.name, version: c.new_version || c.old_version || "" } })
                       .concat(dlg.others.map(function(o) { return { label: dlg.kindName(o.kind), tint: Theme.c.violet, name: o.title, version: (o.old ? o.old + " → " : "") + o.new } }))
                delegate: RowLayout {
                    required property var modelData
                    width: list.width; height: 28; spacing: 10
                    Text { text: modelData.label; color: modelData.tint; font.pixelSize: 12; font.weight: Font.DemiBold; Layout.preferredWidth: 110; leftPadding: 6 }
                    Text { text: modelData.name; color: Theme.c.text; font.pixelSize: 13; Layout.fillWidth: true; elide: Text.ElideMiddle }
                    Text { text: modelData.version; color: Theme.c.textSecondary; font.pixelSize: 12; rightPadding: 6 }
                }
            }
        }
        Repeater {
            model: dlg.plan.warnings || []
            RowLayout {
                required property string modelData
                Layout.fillWidth: true; spacing: 8
                Icon { name: "warn"; size: 16; color: Theme.c.warning; Layout.alignment: Qt.AlignTop }
                Text { text: modelData; color: Theme.c.warning; font.pixelSize: 13; wrapMode: Text.WordWrap; Layout.fillWidth: true }
            }
        }
        Repeater {
            model: dlg.plan.notes || []
            RowLayout {
                required property var modelData
                Layout.fillWidth: true; spacing: 8
                Icon { name: modelData.icon; size: 16; color: Theme.c.accent; Layout.alignment: Qt.AlignTop }
                Text { text: modelData.text; color: Theme.c.text; font.pixelSize: 13; wrapMode: Text.WordWrap; Layout.fillWidth: true }
            }
        }
        RowLayout {
            Layout.fillWidth: true; Layout.topMargin: 6; spacing: 10
            Icon { name: "lock"; size: 14; visible: !!dlg.plan.auth }
            Text { Layout.fillWidth: true; text: dlg.plan.auth || ""; color: Theme.c.textSecondary; font.pixelSize: 12; wrapMode: Text.WordWrap }
            Button2 { text: "Cancel"; onClicked: Updates.dismissPlan() }
            Button2 { primary: true; text: dlg.plan.button || "Continue"; iconName: dlg.plan.type === "update" ? "download" : ""; onClicked: Updates.confirm() }
        }
    }
}
