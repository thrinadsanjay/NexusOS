import QtQuick
import QtQuick.Layouts
import NexusSoftware

// Search field + Updates button shown at the top of the list pages.
RowLayout {
    id: header
    spacing: 14
    SearchField {
        id: field
        Layout.fillWidth: true
        implicitHeight: 38
        radius: 19
        placeholder: "Search apps, tools and Nexus Applications"
        onEdited: function(text) {
            Software.search(text)
            if (text !== "" && win.view !== "results") { Software.showCategory(""); Software.search(text); win.go("results") }
        }
        Connections { target: win; function onFocusSearch() { field.forceActiveFocus() } }
    }
    Button2 {
        implicitHeight: 38
        iconName: "refresh"
        text: Software.updates.length > 0 ? "Updates · " + Software.updates.length : "Updates"
        onClicked: win.go("updates")
    }
}
