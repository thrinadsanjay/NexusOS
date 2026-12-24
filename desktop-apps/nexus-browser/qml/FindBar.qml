import QtQuick
import QtQuick.Controls.Basic as B
import QtWebEngine
import NexusBrowser

Rectangle {
    id: fb
    property var window
    visible: false
    width: 380; height: 44; radius: 12
    color: Theme.c.popup; border.color: Theme.c.border
    function open() { visible = true; field.forceActiveFocus(); field.selectAll() }
    function close() { visible = false; const v = window.current && window.current.view; if (v) { v.findText(""); v.forceActiveFocus() } }
    function next(back) {
        const v = window.current && window.current.view
        if (!v) return
        if (!visible) { open(); return }
        v.findText(field.text, back ? WebEngineView.FindBackward : 0)
    }
    B.TextField {
        id: field
        anchors.left: parent.left; anchors.leftMargin: 12; anchors.right: counter.left; anchors.verticalCenter: parent.verticalCenter
        placeholderText: "Find in page"; placeholderTextColor: Theme.c.textSecondary
        color: Theme.c.text; font.pixelSize: 13; background: null
        onTextChanged: { const v = fb.window.current && fb.window.current.view; if (v) v.findText(text) }
        onAccepted: fb.next(false)
        Keys.onEscapePressed: fb.close()
    }
    Text { id: counter; anchors.right: btns.left; anchors.rightMargin: 6; anchors.verticalCenter: parent.verticalCenter; text: field.text ? (fb.window.findMatches ? fb.window.findActive + "/" + fb.window.findMatches : "0/0") : ""; color: Theme.c.textSecondary; font.pixelSize: 12 }
    Row {
        id: btns
        anchors.right: parent.right; anchors.rightMargin: 6; anchors.verticalCenter: parent.verticalCenter
        IconButton { implicitWidth: 30; implicitHeight: 30; iconSize: 15; iconName: "up"; tip: "Previous (Shift+F3)"; onClicked: fb.next(true) }
        IconButton { implicitWidth: 30; implicitHeight: 30; iconSize: 15; iconName: "down"; tip: "Next (F3)"; onClicked: fb.next(false) }
        IconButton { implicitWidth: 30; implicitHeight: 30; iconSize: 15; iconName: "close"; tip: "Close (Esc)"; onClicked: fb.close() }
    }
}
