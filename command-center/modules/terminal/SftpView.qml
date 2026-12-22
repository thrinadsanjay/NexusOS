import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import Nexus.Design

// Files on the selected server (SFTP): path bar, folders first, drag-and-drop upload.
Item {
    id: view
    objectName: "sftpView"
    property var controller
    property var confirm
    property var profile: null
    readonly property var d: controller ? controller.data : ({})
    readonly property bool ready: !!profile && d.sftpFor === profile.id
    readonly property string path: d.remotePath || "/"
    readonly property var parts: path === "/" ? [] : path.split("/").filter(x => x)
    property var current: null
    readonly property var transfer: (d.transfers || [])[0] || null

    function size(n) {
        if (n >= 1e9) return (n / 1e9).toFixed(1) + " GB"
        if (n >= 1e6) return (n / 1e6).toFixed(1) + " MB"
        if (n >= 1e3) return (n / 1e3).toFixed(1) + " KB"
        return n + " B"
    }
    function date(ts) {
        const dt = new Date(ts * 1000), now = new Date()
        if (dt.toDateString() === now.toDateString()) return "today " + dt.toLocaleTimeString(Qt.locale(), "hh:mm")
        return dt.toLocaleDateString(Qt.locale(), dt.getFullYear() === now.getFullYear() ? "d MMM" : "d MMM yyyy")
    }
    function go(p) { current = null; controller.sftpList(p || "/") }
    function up() { go("/" + parts.slice(0, -1).join("/")) }
    onPathChanged: current = null

    FileDialog { id: uploadDialog; title: "Upload to " + view.path; fileMode: FileDialog.OpenFiles; onAccepted: { for (const f of selectedFiles) view.controller.sftpUpload(f.toString(), view.path) } }
    FolderDialog { id: downloadDialog; title: "Download to"; onAccepted: view.controller.sftpDownload(view.current.path, selectedFolder.toString()) }

    ColumnLayout {
        anchors.fill: parent
        spacing: Theme.s2

        RowLayout {
            spacing: Theme.s2
            Layout.fillWidth: true
            Flow {
                Layout.fillWidth: true
                spacing: 2
                Repeater {
                    model: ["/", ...view.parts]
                    Row {
                        id: crumb
                        required property string modelData
                        required property int index
                        spacing: 2
                        Text { visible: crumb.index > 1; text: "›"; color: Theme.c.textSecondary; font.family: "monospace"; anchors.verticalCenter: parent.verticalCenter }
                        Rectangle {
                            readonly property bool last: crumb.index === view.parts.length
                            width: crumbText.implicitWidth + 12; height: 26; radius: Theme.radiusSmall
                            color: crumbHover.hovered && !last ? Theme.c.surfaceElevated : "transparent"
                            Text {
                                id: crumbText
                                anchors.centerIn: parent
                                text: crumb.modelData
                                color: parent.last ? Theme.c.text : Theme.c.textSecondary
                                font.family: "monospace"; font.pixelSize: Theme.fontBody
                            }
                            HoverHandler { id: crumbHover }
                            TapHandler { onTapped: view.go("/" + view.parts.slice(0, crumb.index).join("/")) }
                        }
                    }
                }
            }
            NxButton { text: "Upload"; iconName: "up"; enabled: view.ready; onClicked: uploadDialog.open() }
            NxButton { text: "Download"; iconName: "down"; enabled: view.ready && !!view.current && !view.current.is_dir; onClicked: downloadDialog.open() }
            NxButton { text: "New folder"; iconName: "newfolder"; enabled: view.ready; onClicked: { nameDialog.mode = "mkdir"; nameDialog.open() } }
            NxIconButton {
                id: filesMore
                iconName: "more"; tip: "More"; enabled: view.ready
                onClicked: filesMenu.popup(filesMore, 0, filesMore.height)
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: Theme.radius + 2
            color: "transparent"
            border.color: drop.containsDrag ? Theme.c.accent : Theme.c.border
            clip: true

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 1
                spacing: 0
                Rectangle {
                    Layout.fillWidth: true
                    height: 32
                    color: Theme.c.surfaceElevated
                    radius: Theme.radius
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: Theme.s3 + 28; anchors.rightMargin: Theme.s3
                        spacing: Theme.s2
                        Repeater {
                            model: [["NAME", 0], ["SIZE", 100], ["MODIFIED", 140], ["PERMISSIONS", 110]]
                            Text {
                                required property var modelData
                                text: modelData[0]
                                Layout.fillWidth: modelData[1] === 0
                                Layout.preferredWidth: modelData[1]
                                color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; font.weight: Font.DemiBold; font.letterSpacing: 0.6
                            }
                        }
                    }
                }
                ListView {
                    id: list
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    visible: view.ready
                    model: view.ready ? [...(view.parts.length ? [{ name: "..", path: "", is_dir: true, up: true, size: 0, mtime: 0, mode: "" }] : []), ...(view.d.remote || [])] : []
                    delegate: Rectangle {
                        id: row
                        required property var modelData
                        readonly property bool cur: !!view.current && view.current.path === modelData.path && !modelData.up
                        width: list.width
                        height: 38
                        color: cur ? Theme.c.backgroundSecondary : rowHover.hovered ? Theme.c.surfaceElevated : "transparent"
                        HoverHandler { id: rowHover }
                        TapHandler {
                            onTapped: if (!row.modelData.up) view.current = row.modelData
                            onDoubleTapped: row.modelData.up ? view.up() : row.modelData.is_dir ? view.go(row.modelData.path) : (view.current = row.modelData, downloadDialog.open())
                        }
                        TapHandler { acceptedButtons: Qt.RightButton; onTapped: if (!row.modelData.up) { view.current = row.modelData; filesMenu.popup() } }
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.c.border; opacity: 0.5 }
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: Theme.s3; anchors.rightMargin: Theme.s3
                            spacing: Theme.s2
                            NxIcon { name: row.modelData.is_dir ? "folder" : "file"; size: 16; color: row.modelData.is_dir ? Theme.c.accent : Theme.c.textSecondary; Layout.preferredWidth: 20 }
                            Text { text: row.modelData.name; Layout.fillWidth: true; elide: Text.ElideMiddle; color: Theme.c.text; font.family: "monospace"; font.pixelSize: Theme.fontBody }
                            Text { text: row.modelData.is_dir ? "" : view.size(row.modelData.size); Layout.preferredWidth: 100; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody }
                            Text { text: row.modelData.mtime ? view.date(row.modelData.mtime) : ""; Layout.preferredWidth: 140; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody }
                            Text { text: row.modelData.mode; Layout.preferredWidth: 110; color: Theme.c.textSecondary; font.family: "monospace"; font.pixelSize: Theme.fontSmall + 1 }
                        }
                    }
                    Text { anchors.centerIn: parent; visible: view.ready && list.count === 0; text: "Empty folder"; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                }
                ColumnLayout {
                    visible: !view.ready
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: Theme.s2
                    Item { Layout.fillHeight: true }
                    BusyIndicator { Layout.alignment: Qt.AlignHCenter; running: !!view.controller && view.controller.busy; visible: running }
                    Text {
                        Layout.alignment: Qt.AlignHCenter
                        Layout.maximumWidth: 460
                        horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                        text: view.controller && view.controller.busy ? "Connecting…" : view.controller && view.controller.error ? view.controller.error : "Not connected"
                        color: Theme.c.textSecondary; font.family: Theme.fontFamily
                    }
                    NxButton {
                        Layout.alignment: Qt.AlignHCenter
                        visible: !(view.controller && view.controller.busy) && !!view.profile
                        text: "Try again"
                        onClicked: view.controller.sftpOpen(view.profile.id)
                    }
                    Item { Layout.fillHeight: true }
                }
            }
            DropArea {
                id: drop
                anchors.fill: parent
                enabled: view.ready
                onDropped: e => { for (const u of e.urls) view.controller.sftpUpload(u.toString(), view.path) }
            }
        }

        Rectangle {
            visible: !!view.transfer
            Layout.fillWidth: true
            implicitHeight: 56
            radius: Theme.radius + 2
            color: Theme.c.background; border.color: Theme.c.border
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.s3; anchors.rightMargin: Theme.s3
                spacing: Theme.s3
                NxIcon { name: view.transfer && view.transfer.kind === "upload" ? "up" : "down"; size: 16; color: Theme.c.accent }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    RowLayout {
                        Text { text: view.transfer ? view.transfer.name : ""; color: Theme.c.text; font.family: "monospace"; font.pixelSize: Theme.fontBody; Layout.fillWidth: true; elide: Text.ElideMiddle }
                        Text { text: view.transfer && view.transfer.total ? view.size(view.transfer.done) + " of " + view.size(view.transfer.total) : ""; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                    }
                    NxProgress { Layout.fillWidth: true; levels: false; value: view.transfer && view.transfer.total ? view.transfer.done / view.transfer.total : 0 }
                }
                NxButton { text: "Cancel"; onClicked: view.controller.cancelTransfer() }
            }
        }
        Text {
            visible: view.ready
            text: "Drop files here to upload to " + view.path
            color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
        }
    }

    Menu {
        id: filesMenu
        MenuItem { text: "Download…"; enabled: !!view.current && !view.current.is_dir; onTriggered: downloadDialog.open() }
        MenuItem { text: "Rename…"; enabled: !!view.current; onTriggered: { nameDialog.mode = "rename"; nameDialog.open() } }
        MenuItem { text: "Refresh"; onTriggered: view.go(view.path) }
        MenuSeparator {}
        MenuItem {
            text: "Delete…"; enabled: !!view.current
            onTriggered: {
                const p = view.current.path
                view.confirm.ask("Delete " + view.current.name + "?", "It is removed from the server.", [p], "Delete", true, () => view.controller.sftpDelete(p))
            }
        }
    }

    Dialog {
        id: nameDialog
        property string mode: "mkdir"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: 420
        modal: true
        padding: Theme.s4
        header: null
        footer: null
        onAboutToShow: { nameField.text = mode === "rename" && view.current ? view.current.name : ""; Qt.callLater(() => { nameField.forceActiveFocus(); nameField.selectAll() }) }
        background: Rectangle { color: Theme.c.surface; border.color: Theme.c.border; radius: Theme.radius + 6 }
        function accept_() {
            const n = nameField.text.trim()
            if (!n || n.indexOf("/") >= 0) return
            const base = view.path === "/" ? "" : view.path
            if (mode === "mkdir") view.controller.sftpMkdir(base + "/" + n)
            else view.controller.sftpRename(view.current.path, base + "/" + n)
            close()
        }
        contentItem: ColumnLayout {
            spacing: Theme.s3
            Text { text: nameDialog.mode === "mkdir" ? "New folder" : "Rename"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle; font.weight: Font.DemiBold }
            NxTextField { id: nameField; Layout.fillWidth: true; font.family: "monospace"; onAccepted: nameDialog.accept_() }
            RowLayout {
                Item { Layout.fillWidth: true }
                NxButton { text: "Cancel"; onClicked: nameDialog.close() }
                NxButton { text: nameDialog.mode === "mkdir" ? "Create" : "Rename"; variant: "primary"; enabled: nameField.text.trim().length > 0 && nameField.text.indexOf("/") < 0; onClicked: nameDialog.accept_() }
            }
        }
    }
}
