import QtQuick
import QtQuick.Layouts
import NexusSoftware

Dialog2 {
    id: cf
    property string text: ""
    property string confirmText: "OK"
    property var onConfirm: null
    width: 440
    function ask(t, body, confirm, fn) { title = t; text = body; confirmText = confirm; onConfirm = fn; open() }
    Label2 { Layout.fillWidth: true; text: cf.text; visible: cf.text !== "" }
    buttons: [
        Button2 { text: "Cancel"; flat: true; onClicked: cf.close() },
        Button2 { text: cf.confirmText; primary: true; onClicked: { cf.close(); if (cf.onConfirm) cf.onConfirm() } }
    ]
}
