import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusFiles.Backend

// Properties: general facts, opens-with, permissions (your own files) and checksums.
Dialog2 {
    id: pd
    property var info: ({})
    property string page: "general"
    property string sizeText: ""
    property var sums: ({})
    property string compare: ""
    width: 500
    title: info.name || ""
    function show(path) {
        info = Files.info(path)
        page = "general"
        sums = ({})
        compare = ""
        sizeText = info.isDir ? "Calculating…" : info.sizeText + " (" + info.bytesText + ")"
        if (info.isDir) Files.measure(path)
        var apps = info.isDir ? [] : Files.appsFor(path)
        opensWith = apps.length ? apps[0].name : ""
        open()
    }
    property string opensWith: ""
    Connections {
        target: Files
        function onFolderSize(path, text) { if (path === pd.info.path) pd.sizeText = text }
        function onChecksumReady(path, result) { if (path === pd.info.path) pd.sums = Object.assign({}, pd.sums, result) }
    }
    Row {
        spacing: 8
        Repeater {
            model: pd.info.isDir ? [["general", "General"], ["permissions", "Permissions"]] : [["general", "General"], ["permissions", "Permissions"], ["checksums", "Checksums"]]
            Rectangle {
                required property var modelData
                width: tl.implicitWidth + 24; height: 30; radius: 15
                color: pd.page === modelData[0] ? Theme.c.accent : Theme.c.surfaceElevated
                Text { id: tl; anchors.centerIn: parent; text: parent.modelData[1]; color: pd.page === parent.modelData[0] ? Theme.c.textOnAccent : Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: pd.page = parent.modelData[0] }
            }
        }
    }
    GridLayout {
        visible: pd.page === "general"
        Layout.fillWidth: true
        columns: 2; columnSpacing: 16; rowSpacing: 10
        FileIcon { Layout.rowSpan: 1; size: 48; icon: pd.info.icon || ""; generic: pd.info.genericIcon || ""; name: pd.info.name || ""; path: pd.info.path || ""; mime: pd.info.mime || ""; thumb: !!pd.info.thumb }
        Text { Layout.fillWidth: true; text: pd.info.kind || ""; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.Medium; wrapMode: Text.Wrap }
        Key { text: "Location" } Val { text: (pd.info.folder || "").replace(Files.home, "~") }
        Key { text: "Size" } Val { text: pd.sizeText }
        Key { text: "Link to"; visible: !!pd.info.isLink } Val { text: pd.info.target || ""; visible: !!pd.info.isLink }
        Key { text: "Opens with"; visible: pd.opensWith !== "" }
        RowLayout {
            visible: pd.opensWith !== ""
            Val { text: pd.opensWith }
            Button2 { text: "Change…"; flat: true; onClicked: { pd.close(); window.openWithDialog.show([pd.info.path]) } }
        }
        Key { text: "Created"; visible: !!pd.info.created } Val { text: pd.info.created || ""; visible: !!pd.info.created }
        Key { text: "Modified" } Val { text: pd.info.modified || "" }
        Key { text: "Accessed" } Val { text: pd.info.accessed || "" }
    }
    GridLayout {
        id: perms
        visible: pd.page === "permissions"
        Layout.fillWidth: true
        columns: 4; columnSpacing: 18; rowSpacing: 10
        property int mode: pd.info.mode || 0
        Key { text: "Owner" } Val { Layout.columnSpan: 3; text: (pd.info.owner || "") + (pd.info.mine ? " (you)" : "") }
        Key { text: "Group" } Val { Layout.columnSpan: 3; text: pd.info.group || "" }
        Item { implicitWidth: 1 } Key { text: "Read" } Key { text: "Write" } Key { text: pd.info.isDir ? "Open" : "Run" }
        Repeater {
            model: [["Owner", 6], ["Group", 3], ["Others", 0]]
            delegate: Item {
                required property var modelData
                Layout.columnSpan: 4
                Layout.fillWidth: true
                implicitHeight: 26
                RowLayout {
                    anchors.fill: parent
                    spacing: 18
                    Key { Layout.preferredWidth: 76; text: parent.parent.modelData[0] }
                    Repeater {
                        model: [4, 2, 1]
                        Check {
                            required property int modelData
                            Layout.preferredWidth: 52
                            enabled: !!pd.info.mine
                            readonly property int bit: modelData << parent.parent.modelData[1]
                            checked: (perms.mode & bit) !== 0
                            onToggled: if (Files.chmod(pd.info.path, checked ? perms.mode | bit : perms.mode & ~bit)) pd.info = Files.info(pd.info.path)
                        }
                    }
                }
            }
        }
        Label2 { visible: !pd.info.mine; Layout.columnSpan: 4; Layout.fillWidth: true; text: "Only the owner can change these." }
    }
    ColumnLayout {
        visible: pd.page === "checksums"
        Layout.fillWidth: true
        spacing: 10
        Repeater {
            model: [["md5", "MD5"], ["sha1", "SHA-1"], ["sha256", "SHA-256"], ["sha512", "SHA-512"]]
            delegate: RowLayout {
                required property var modelData
                Layout.fillWidth: true
                spacing: 10
                Key { Layout.preferredWidth: 64; text: modelData[1] }
                Text {
                    Layout.fillWidth: true
                    text: pd.sums[parent.modelData[0]] || (pd.sums.error || "")
                    color: pd.compare && pd.sums[parent.modelData[0]] === pd.compare.trim().toLowerCase() ? Theme.c.positive : Theme.c.textSecondary
                    font.family: "monospace"; font.pixelSize: 11
                    wrapMode: Text.WrapAnywhere
                }
                Button2 {
                    text: pd.sums[parent.modelData[0]] ? "Copy" : "Calculate"; flat: true
                    onClicked: pd.sums[parent.modelData[0]] ? Files.copyPaths([pd.sums[parent.modelData[0]]]) : Files.checksum(pd.info.path, [parent.modelData[0]])
                }
            }
        }
        Field { Layout.fillWidth: true; placeholderText: "Paste a checksum to compare"; onTextEdited: pd.compare = text }
        Label2 {
            visible: pd.compare.trim() !== ""
            readonly property bool match: Object.keys(pd.sums).some(function (k) { return pd.sums[k] === pd.compare.trim().toLowerCase() })
            text: match ? "✓ Matches" : (Object.keys(pd.sums).length ? "Doesn't match any calculated checksum" : "Calculate a checksum to compare")
            color: match ? Theme.c.positive : Theme.c.textSecondary
        }
    }
    buttons: [Button2 { text: "Close"; primary: true; onClicked: pd.close() }]
    component Key: Text { color: Theme.c.textTertiary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall + 1 }
    component Val: Text { Layout.fillWidth: true; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; wrapMode: Text.WrapAnywhere }
}
