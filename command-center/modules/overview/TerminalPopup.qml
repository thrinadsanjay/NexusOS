import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import Nexus.Design

// Home → Terminal: folder (recent ones one click away) and shell, then a Konsole tab.
Popup {
    id: pop
    objectName: "terminalPopup"
    property var controller
    readonly property var td: controller && controller.data.terminal ? controller.data.terminal : ({ shells: [], recent: [] })
    property string folder: "~"
    property string shell: ""
    width: 400
    padding: Theme.s4
    modal: false
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    onAboutToShow: {
        controller.loadTerminal()
        folder = td.recent.length ? td.recent[0].path : "~"
        if (!shell) shell = td.shells.length ? td.shells[0] : "bash"
        Qt.callLater(() => folderField.forceActiveFocus())
    }
    background: Rectangle { color: Theme.c.surfaceElevated; border.color: Theme.c.border; radius: Theme.radius + 2 }

    function open_(path) {
        controller.openTerminal(shell, path || folder)
        pop.close()
    }
    function ago(ts) {
        const s = Date.now() / 1000 - ts
        if (s < 86400 && new Date(ts * 1000).getDate() === new Date().getDate()) return "today"
        if (s < 2 * 86400) return "yesterday"
        return Math.floor(s / 86400) + " days ago"
    }

    FolderDialog {
        id: folderDialog
        title: "Open a terminal in"
        onAccepted: pop.folder = pop.controller.folderPath(selectedFolder.toString())
    }

    contentItem: ColumnLayout {
        spacing: Theme.s2
        RowLayout {
            spacing: Theme.s2
            NxIcon { name: "terminal"; size: 16; color: Theme.c.accent }
            Text { text: "Open a terminal"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle; font.weight: Font.DemiBold; Layout.fillWidth: true }
            Rectangle {
                implicitWidth: kbd.implicitWidth + 12; implicitHeight: 20; radius: 5
                color: "transparent"; border.color: Theme.c.border
                Text { id: kbd; anchors.centerIn: parent; text: "Ctrl+Alt+T"; color: Theme.c.textSecondary; font.family: "monospace"; font.pixelSize: 11 }
            }
        }
        Text { text: "Folder"; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold; Layout.topMargin: Theme.s1 }
        RowLayout {
            spacing: Theme.s2
            NxTextField {
                id: folderField
                objectName: "terminalFolder"
                Layout.fillWidth: true
                text: pop.folder
                font.family: "monospace"
                onTextEdited: pop.folder = text
                onAccepted: pop.open_()
            }
            NxIconButton { iconName: "folder"; tip: "Choose a folder"; onClicked: folderDialog.open() }
        }
        Text {
            visible: pop.td.recent.length > 0
            text: "Recent folders"; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
            Layout.topMargin: Theme.s1
        }
        Repeater {
            model: pop.td.recent
            ItemDelegate {
                id: rec
                required property var modelData
                Layout.fillWidth: true
                implicitHeight: 34
                leftPadding: Theme.s2; rightPadding: Theme.s2
                onClicked: pop.folder = modelData.path
                onDoubleClicked: pop.open_(modelData.path)
                background: Rectangle { radius: Theme.radiusSmall; color: pop.folder === rec.modelData.path ? Theme.c.backgroundSecondary : rec.hovered ? Theme.c.surface : "transparent" }
                contentItem: RowLayout {
                    spacing: Theme.s2
                    NxIcon { name: "folder"; size: 15 }
                    Text { text: rec.modelData.path; color: Theme.c.text; font.family: "monospace"; font.pixelSize: Theme.fontBody; elide: Text.ElideMiddle; Layout.fillWidth: true }
                    Text { text: pop.ago(rec.modelData.ts); color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                }
            }
        }
        Text { visible: pop.td.shells.length > 1; text: "Shell"; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold; Layout.topMargin: Theme.s1 }
        Rectangle {
            visible: pop.td.shells.length > 1
            implicitWidth: shellRow.implicitWidth + 8; implicitHeight: 40; radius: Theme.radiusSmall + 2
            color: Theme.c.background; border.color: Theme.c.border
            Row {
                id: shellRow
                anchors.centerIn: parent
                spacing: 3
                Repeater {
                    model: pop.td.shells
                    Rectangle {
                        id: sh
                        required property string modelData
                        objectName: "shell-" + modelData
                        width: shText.implicitWidth + 28; height: 32; radius: Theme.radiusSmall
                        color: pop.shell === modelData ? Theme.c.backgroundSecondary : "transparent"
                        Text { id: shText; anchors.centerIn: parent; text: sh.modelData; color: pop.shell === sh.modelData ? Theme.c.text : Theme.c.textSecondary; font.family: Theme.fontFamily; font.weight: Font.DemiBold }
                        TapHandler { onTapped: pop.shell = sh.modelData }
                    }
                }
            }
        }
        RowLayout {
            Layout.topMargin: Theme.s2
            Text { text: "Opens a new tab in Konsole"; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; Layout.fillWidth: true }
            NxButton { objectName: "terminalOpen"; text: "Open"; iconName: "terminal"; variant: "primary"; onClicked: pop.open_() }
        }
    }
}
