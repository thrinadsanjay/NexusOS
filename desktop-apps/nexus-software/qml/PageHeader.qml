import QtQuick
import QtQuick.Layouts
import NexusSoftware
import NexusSoftware.Backend

// Search field + Updates button at the top of the list pages. Embedded in the Command Center
// (no sidebar there) it shows the categories as a row of pills instead of the Updates button.
ColumnLayout {
    id: header
    spacing: 14
    RowLayout {
        Layout.fillWidth: true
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
            visible: !win.embedded
            implicitHeight: 38
            iconName: "refresh"
            text: Software.updates.length > 0 ? "Updates · " + Software.updates.length : "Updates"
            onClicked: win.go("updates")
        }
    }
    Flow {
        visible: win.embedded
        Layout.fillWidth: true
        spacing: 8
        Repeater {
            model: [{ key: "", name: "Discover" }].concat(Software.categories)
            Rectangle {
                id: pill
                required property var modelData
                readonly property bool active: modelData.key === "" ? win.view === "discover"
                                                                   : win.view === "results" && Software.query === "" && Software.category === modelData.key
                implicitHeight: 30; implicitWidth: pillRow.implicitWidth + 24; radius: 15
                color: active ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.18) : pillMouse.containsMouse ? Theme.c.surfaceElevated : Theme.c.surface
                border.color: active ? Theme.c.accent : Theme.c.border
                Row {
                    id: pillRow
                    anchors.centerIn: parent
                    spacing: 6
                    Icon {
                        name: ({ "": "home", development: "code", office: "office", graphics: "pen", media: "film", internet: "globe2", games: "game", education: "edu", system: "server" })[pill.modelData.key] || "apps"
                        size: 14; color: pill.active ? Theme.c.accent : Theme.c.textSecondary
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Text { text: pill.modelData.name; color: pill.active ? Theme.c.accent : Theme.c.text; font.pixelSize: Theme.fontBody; anchors.verticalCenter: parent.verticalCenter }
                }
                MouseArea {
                    id: pillMouse
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        if (pill.modelData.key === "") { win.go("discover"); return }
                        Software.search(""); Software.showCategory(pill.modelData.key); win.go("results")
                    }
                }
            }
        }
    }
}
