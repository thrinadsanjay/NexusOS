import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NexusSoftware
import NexusSoftware.Backend

// Confirmation before any change: every package added, upgraded or removed is listed.
Popup {
    id: dlg
    readonly property var plan: Software.plan
    readonly property var changes: plan.changes || []
    readonly property bool removing: plan.action === "remove"
    property bool removeData: false
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(560, parent.width - 80)
    height: Math.min(col.implicitHeight + 48, parent.height - 80)
    modal: true
    visible: !!plan.title
    closePolicy: Popup.CloseOnEscape
    onClosed: if (plan.title) Software.dismissPlan()
    onVisibleChanged: if (visible) removeData = false
    background: Rectangle { color: Theme.c.popup; radius: 16; border.color: Theme.c.border }
    Overlay.modal: Rectangle { color: "#99000000" }

    function verb(a) { return ({ install: "New", upgrade: "Upgrade", remove: "Remove", purge: "Remove + settings", reinstall: "Reinstall" })[a] || a }
    function tint(a) { return a === "remove" || a === "purge" ? Theme.c.negative : a === "upgrade" ? Theme.c.blue : Theme.c.positive }

    ColumnLayout {
        id: col
        anchors.fill: parent; anchors.margins: 24
        spacing: 12
        Text { text: dlg.plan.title || ""; color: Theme.c.text; font.pixelSize: 19; font.weight: Font.Bold; Layout.fillWidth: true; wrapMode: Text.WordWrap }
        Flow {
            Layout.fillWidth: true; spacing: 8
            Repeater {
                model: Object.keys(dlg.plan.counts || {})
                Chip { required property string modelData; text: dlg.plan.counts[modelData] + " " + dlg.verb(modelData).toLowerCase(); tint: dlg.tint(modelData) }
            }
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(list.contentHeight + 12, 240)
            radius: 10; color: Theme.c.field; border.color: Theme.c.border
            ListView {
                id: list
                anchors.fill: parent; anchors.margins: 6
                clip: true
                model: dlg.changes
                delegate: RowLayout {
                    required property var modelData
                    width: list.width; height: 28; spacing: 10
                    Text { text: dlg.verb(modelData.action); color: dlg.tint(modelData.action); font.pixelSize: 12; font.weight: Font.DemiBold; Layout.preferredWidth: 110; leftPadding: 6 }
                    Text { text: modelData.name; color: Theme.c.text; font.pixelSize: 13; Layout.fillWidth: true; elide: Text.ElideMiddle }
                    Text { text: modelData.new_version || modelData.old_version || ""; color: Theme.c.textSecondary; font.pixelSize: 12; rightPadding: 6 }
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
        ColumnLayout {
            visible: (dlg.plan.permissions || []).length > 0
            Layout.fillWidth: true; spacing: 6
            Text { text: "This app can use"; color: Theme.c.textSecondary; font.pixelSize: 12 }
            Flow {
                Layout.fillWidth: true; spacing: 6
                Repeater {
                    model: (dlg.plan.permissions || []).filter(function(p) { return p.value !== "None" && p.value !== "Not connected" })
                    Chip { required property var modelData; text: modelData.label + ": " + modelData.value; tint: modelData.risk === "high" ? Theme.c.warning : Theme.c.textSecondary }
                }
            }
        }
        RowLayout {
            visible: dlg.removing && (dlg.plan.dataOption || "") !== ""
            spacing: 10
            Toggle { checked: dlg.removeData; onToggled: function(on) { dlg.removeData = on } }
            Text { text: dlg.plan.dataOption || ""; color: Theme.c.text; font.pixelSize: 13 }
        }
        RowLayout {
            Layout.fillWidth: true; Layout.topMargin: 6; spacing: 10
            Icon { name: "lock"; size: 14 }
            Text { Layout.fillWidth: true; text: dlg.plan.auth || ""; color: Theme.c.textSecondary; font.pixelSize: 12; wrapMode: Text.WordWrap }
            Button2 { text: "Cancel"; onClicked: Software.dismissPlan() }
            Button2 {
                primary: true
                text: dlg.removing ? "Remove" : "Install"
                iconName: dlg.removing ? "trash" : "download"
                onClicked: Software.confirm(dlg.removeData)
            }
        }
    }
}
