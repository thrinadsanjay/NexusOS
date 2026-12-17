/*
 * The windows of one running application, shown on hover over its rail icon: a live picture of
 * each window (title, close button; click to switch to it), the window count, and "Keep on
 * panel" for an application without a shortcut. One instance is shared by every icon.
 */
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.plasma.components as PlasmaComponents3
import org.kde.kirigami as Kirigami

Item {
    id: previews
    property int row: -1
    property string pinnedId: ""   // shortcut id when the hovered icon is a shortcut
    readonly property var group: { root.runningRevision; return root.groupAt(row) }
    readonly property var windows: { root.runningRevision; return group ? root.windowsOf(row) : [] }
    readonly property int maxCards: 8
    readonly property int columns: Math.max(1, Math.min(windows.length, 4))
    readonly property real cardWidth: Kirigami.Units.gridUnit * 11
    readonly property real thumbHeight: Math.round(cardWidth * 10 / 16)
    // live pictures only while the tooltip window is on screen
    readonly property bool shown: Window.window !== null && Window.window.visible
    // Only ever drawn inside a tooltip window; never inside the panel.
    visible: parent !== null

    function show(newRow, shortcutId) {
        row = newRow
        pinnedId = shortcutId
    }

    implicitWidth: layout.implicitWidth + Kirigami.Units.largeSpacing * 2
    implicitHeight: layout.implicitHeight + Kirigami.Units.largeSpacing * 2

    ColumnLayout {
        id: layout
        anchors.fill: parent
        anchors.margins: Kirigami.Units.largeSpacing
        spacing: Kirigami.Units.largeSpacing

        RowLayout {
            Layout.fillWidth: true
            spacing: Kirigami.Units.smallSpacing * 2
            Kirigami.Icon {
                source: previews.group ? (previews.group.icon || "application-x-executable") : ""
                implicitWidth: Kirigami.Units.iconSizes.smallMedium
                implicitHeight: implicitWidth
            }
            Kirigami.Heading {
                level: 4
                text: previews.pinnedId ? root.entry(previews.pinnedId).title : (previews.group ? previews.group.title : "")
                elide: Text.ElideRight
                Layout.maximumWidth: previews.cardWidth * 1.4
            }
            QQC2.Label {
                visible: previews.windows.length > 1
                text: i18np("%1 window", "%1 windows", previews.windows.length)
                opacity: 0.7
            }
            Item { Layout.fillWidth: true }
            PlasmaComponents3.ToolButton {
                visible: !previews.pinnedId && !!previews.group && root.canPin(previews.group.appId)
                icon.name: "window-pin"
                text: i18n("Keep on panel")
                onClicked: root.pin(previews.group.appId)
            }
        }

        GridLayout {
            columns: previews.columns
            columnSpacing: Kirigami.Units.largeSpacing
            rowSpacing: Kirigami.Units.largeSpacing
            Repeater {
                model: previews.windows.slice(0, previews.maxCards)
                ColumnLayout {
                    id: card
                    required property var modelData
                    spacing: Kirigami.Units.smallSpacing
                    Layout.preferredWidth: previews.cardWidth

                    Rectangle {
                        Layout.preferredWidth: previews.cardWidth
                        Layout.preferredHeight: previews.thumbHeight
                        radius: 8
                        color: "#101E23"
                        border.width: card.modelData.active ? 2 : 1
                        border.color: card.modelData.active || cardMouse.containsMouse ? "#31C6BD" : "#29434A"
                        clip: true

                        Loader {
                            id: live
                            anchors.fill: parent
                            anchors.margins: parent.border.width + 2
                            active: previews.shown && !card.modelData.minimized && card.modelData.uuid !== ""
                            source: "Thumbnail.qml"
                        }
                        Binding {
                            target: live.item
                            property: "uuid"
                            value: card.modelData.uuid
                            when: live.status === Loader.Ready
                        }
                        ColumnLayout {   // no picture: minimised, X11, or no PipeWire module
                            anchors.centerIn: parent
                            visible: !(live.item && live.item.ready)
                            Kirigami.Icon {
                                Layout.alignment: Qt.AlignHCenter
                                source: previews.group ? (previews.group.icon || "application-x-executable") : ""
                                implicitWidth: Kirigami.Units.iconSizes.large
                                implicitHeight: implicitWidth
                                opacity: card.modelData.minimized ? 0.5 : 0.85
                            }
                            QQC2.Label {
                                Layout.alignment: Qt.AlignHCenter
                                visible: card.modelData.minimized
                                text: i18n("Minimised")
                                opacity: 0.7
                            }
                        }
                        MouseArea {
                            id: cardMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            acceptedButtons: Qt.LeftButton | Qt.MiddleButton
                            onClicked: mouse => {
                                if (mouse.button === Qt.MiddleButton) root.closeWindow(card.modelData.index)
                                else root.activateWindow(card.modelData.index)
                            }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        QQC2.Label {
                            Layout.fillWidth: true
                            text: card.modelData.title
                            elide: Text.ElideRight
                            font.bold: card.modelData.active
                        }
                        PlasmaComponents3.ToolButton {
                            icon.name: "window-close"
                            display: QQC2.AbstractButton.IconOnly
                            text: i18n("Close window")
                            QQC2.ToolTip.text: text
                            QQC2.ToolTip.visible: hovered
                            onClicked: root.closeWindow(card.modelData.index)
                        }
                    }
                }
            }
        }
        QQC2.Label {
            visible: previews.windows.length > previews.maxCards
            text: i18n("and %1 more", previews.windows.length - previews.maxCards)
            opacity: 0.7
        }
    }
}
