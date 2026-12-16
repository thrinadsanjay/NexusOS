/*
 * Minimized launcher: one icon per shortcut, the name on hover, a running dot, keyboard
 * navigation (Tab / arrow keys, Enter to start), a right-click menu (add application, remove,
 * move). A column in a vertical panel, a row in a horizontal one.
 */
import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.extras as PlasmaExtras
import org.kde.kirigami as Kirigami

Item {
    id: rail
    readonly property int cell: Kirigami.Units.gridUnit * 2.6
    readonly property color accent: "#31C6BD"
    readonly property color text: "#E8F1F2"
    readonly property bool horizontal: Plasmoid.formFactor === PlasmaCore.Types.Horizontal
    Layout.preferredWidth: horizontal ? column.implicitWidth : cell
    Layout.minimumWidth: horizontal ? column.implicitWidth : -1
    Layout.maximumWidth: horizontal ? column.implicitWidth : -1
    Layout.preferredHeight: horizontal ? cell : column.implicitHeight
    Layout.minimumHeight: horizontal ? -1 : column.implicitHeight
    Layout.maximumHeight: horizontal ? -1 : column.implicitHeight

    property string menuFor: ""   // id of the icon the right-click menu belongs to
    PlasmaExtras.Menu {
        id: menu
        PlasmaExtras.MenuItem {
            text: i18n("Add application…")
            icon: "list-add"
            onClicked: root.openSettings()
        }
        PlasmaExtras.MenuItem {
            text: i18n("Remove from panel")
            icon: "list-remove"
            enabled: rail.menuFor !== "" && rail.menuFor !== "more"
            onClicked: root.removeItem(rail.menuFor)
        }
        PlasmaExtras.MenuItem {
            text: rail.horizontal ? i18n("Move left") : i18n("Move up")
            icon: rail.horizontal ? "go-previous" : "go-up"
            enabled: (Plasmoid.configuration.items || []).indexOf(rail.menuFor) > 0
            onClicked: root.moveItem(rail.menuFor, -1)
        }
        PlasmaExtras.MenuItem {
            text: rail.horizontal ? i18n("Move right") : i18n("Move down")
            icon: rail.horizontal ? "go-next" : "go-down"
            enabled: { const l = Plasmoid.configuration.items || []; const i = l.indexOf(rail.menuFor); return i >= 0 && i < l.length - 1 }
            onClicked: root.moveItem(rail.menuFor, 1)
        }
        PlasmaExtras.MenuItem {
            text: i18n("Shortcut settings…")
            icon: "configure"
            onClicked: root.openSettings()
        }
    }

    GridLayout {
        id: column
        width: rail.horizontal ? implicitWidth : parent.width
        height: rail.horizontal ? parent.height : implicitHeight
        flow: rail.horizontal ? GridLayout.LeftToRight : GridLayout.TopToBottom
        rows: rail.horizontal ? 1 : -1
        columns: rail.horizontal ? -1 : 1
        rowSpacing: Kirigami.Units.smallSpacing
        columnSpacing: Kirigami.Units.smallSpacing

        Repeater {
            model: root.visibleItems
            PlasmaCore.ToolTipArea {
                id: entry
                required property string modelData
                required property int index
                readonly property var e: root.entry(modelData)
                readonly property var state: root.runningOf(modelData)
                Layout.fillWidth: !rail.horizontal
                Layout.fillHeight: rail.horizontal
                implicitHeight: rail.cell
                implicitWidth: rail.cell
                mainText: e.title
                subText: e.description
                location: Plasmoid.location
                activeFocusOnTab: true
                Accessible.role: Accessible.Button
                Accessible.name: e.title
                Keys.onPressed: event => {
                    if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space) { root.activate(modelData); event.accepted = true }
                    else if (event.key === Qt.Key_Down || event.key === Qt.Key_Right) { nextItemInFocusChain(true).forceActiveFocus(); event.accepted = true }
                    else if (event.key === Qt.Key_Up || event.key === Qt.Key_Left) { nextItemInFocusChain(false).forceActiveFocus(); event.accepted = true }
                }

                Rectangle {   // hover / focus / active background
                    anchors.centerIn: parent
                    width: rail.cell - Kirigami.Units.smallSpacing * 2
                    height: width
                    radius: 10
                    color: mouse.containsMouse || entry.activeFocus ? Qt.rgba(49 / 255, 198 / 255, 189 / 255, 0.16)
                         : entry.state && entry.state.active ? Qt.rgba(49 / 255, 198 / 255, 189 / 255, 0.1) : "transparent"
                    border.color: mouse.containsMouse || entry.activeFocus ? Qt.rgba(49 / 255, 198 / 255, 189 / 255, 0.65) : "transparent"
                    border.width: 1
                    Behavior on color { ColorAnimation { duration: Kirigami.Units.shortDuration } }
                }
                Kirigami.Icon {
                    anchors.centerIn: parent
                    width: entry.e.logo ? Kirigami.Units.iconSizes.medium : Kirigami.Units.iconSizes.smallMedium
                    height: width
                    source: root.iconSource(entry.modelData)
                    isMask: root.isMask(entry.modelData)
                    color: mouse.containsMouse || entry.activeFocus ? rail.accent : rail.text
                }
                Rectangle {   // running indicator (left edge, like a dock dot)
                    visible: !!entry.state
                    width: 3; height: entry.state && entry.state.active ? 18 : 8; radius: 1.5
                    anchors { left: parent.left; leftMargin: 1; verticalCenter: parent.verticalCenter }
                    color: rail.accent
                    Behavior on height { NumberAnimation { duration: Kirigami.Units.shortDuration } }
                }
                MouseArea {
                    id: mouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
                    onClicked: mouse => {
                        if (mouse.button === Qt.RightButton) { rail.menuFor = entry.modelData; menu.visualParent = entry; menu.openRelative() }
                        else if (mouse.button === Qt.MiddleButton) root.launch(entry.modelData)
                        else root.activate(entry.modelData)
                    }
                }
            }
        }
    }
}
