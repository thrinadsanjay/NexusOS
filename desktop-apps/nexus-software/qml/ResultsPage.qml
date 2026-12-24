import QtQuick
import QtQuick.Layouts
import NexusSoftware
import NexusSoftware.Backend

Item {
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 24; anchors.leftMargin: 28; spacing: 0
        PageHeader { Layout.fillWidth: true }
        Text {
            Layout.topMargin: 22; Layout.bottomMargin: 14
            text: Software.query !== "" ? "Results for “" + Software.query + "”"
                : (Software.categories.find(function(c) { return c.key === Software.category }) || { name: "All apps" }).name
            color: Theme.c.text; font.pixelSize: Theme.fontDisplay; font.weight: Font.Bold
        }
        AppGrid { Layout.fillWidth: true; Layout.fillHeight: true; model: Software.results }
        Text {
            visible: Software.results.length === 0 && !Software.loading
            Layout.fillWidth: true; Layout.fillHeight: true
            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
            color: Theme.c.textSecondary
            text: Software.sources.flathub.enabled ? "Nothing found" : "Nothing found in APT. Turning on Flathub in Sources adds more apps."
        }
    }
}
