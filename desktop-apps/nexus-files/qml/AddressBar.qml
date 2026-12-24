import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusFiles.Backend

// Breadcrumbs; click empty space (or Ctrl+L) to type a path.
Rectangle {
    id: ab
    property Item pane
    property bool editing: false
    readonly property string path: pane ? pane.path : ""
    implicitHeight: Theme.controlHeight
    radius: 8
    color: Theme.c.field
    border.color: editing ? Theme.c.accent : Theme.c.border
    function edit() { editing = true; input.text = path.endsWith(":") || path === "trash:///" ? "" : path; input.forceActiveFocus(); input.selectAll() }
    function crumbs() {
        if (!pane) return []
        if (pane.title && (path.endsWith(":") || path === "trash:///")) return [{ name: pane.title, path: path }]
        var out = [], home = Files.home, base = ""
        var rest = path
        if (path === home || path.indexOf(home + "/") === 0) { out.push({ name: "Home folder", path: home }); base = home; rest = path.slice(home.length) }
        else out.push({ name: "This PC", path: "computer:" })
        var parts = rest.split("/").filter(function (s) { return s !== "" })
        for (var i = 0; i < parts.length; i++) { base = base + "/" + parts[i]; out.push({ name: parts[i], path: base }) }
        return out
    }
    MouseArea { anchors.fill: parent; cursorShape: Qt.IBeamCursor; onClicked: ab.edit() }
    Flickable {
        id: fl
        visible: !ab.editing
        anchors.fill: parent; anchors.leftMargin: 6; anchors.rightMargin: 6
        contentWidth: crumbRow.width
        clip: true
        interactive: contentWidth > width
        onContentWidthChanged: contentX = Math.max(0, contentWidth - width)
        Row {
            id: crumbRow
            height: fl.height
            Repeater {
                model: ab.crumbs()
                delegate: Row {
                    id: cr
                    required property var modelData
                    required property int index
                    height: crumbRow.height
                    Icon { visible: cr.index > 0; name: "chev"; size: 13; anchors.verticalCenter: parent.verticalCenter }
                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: ct.implicitWidth + 14; height: 26; radius: 6
                        color: cma.containsMouse ? Theme.c.surfaceElevated : (cdrop.containsDrag ? Theme.c.backgroundSecondary : "transparent")
                        Text { id: ct; anchors.centerIn: parent; text: cr.modelData.name; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody }
                        MouseArea { id: cma; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.LeftButton | Qt.MiddleButton
                            onClicked: (mouse) => mouse.button === Qt.MiddleButton ? window.newTab(cr.modelData.path) : ab.pane.go(cr.modelData.path) }
                        DropArea { id: cdrop; anchors.fill: parent; enabled: !cr.modelData.path.endsWith(":"); onDropped: (d) => ab.pane.dropInto(cr.modelData.path, d) }
                    }
                }
            }
        }
    }
    B.TextField {
        id: input
        visible: ab.editing
        anchors.fill: parent
        leftPadding: 12
        color: Theme.c.text
        font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
        selectionColor: Theme.c.accent; selectedTextColor: Theme.c.textOnAccent
        background: null
        Keys.onEscapePressed: { ab.editing = false; ab.pane.focusView() }
        onAccepted: {
            var t = text.trim()
            ab.editing = false
            if (/^(smb|sftp|ftp|ftps|dav|davs|nfs|afp):\/\//.test(t) || t.indexOf("\\\\") === 0) window.connectDialog.openFor(t)
            else if (t) ab.pane.go(t)
        }
        onActiveFocusChanged: if (!activeFocus) ab.editing = false
    }
}
