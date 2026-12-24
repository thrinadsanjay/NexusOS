import QtQuick
import QtQuick.Controls.Basic as B
import NexusMedia

Rectangle {
    id: lf
    property string value: ""
    signal committed(string value)
    width: 150; height: 32; radius: 8
    color: Theme.c.background
    border.color: tf.activeFocus ? Theme.c.accent : Theme.c.border
    B.TextField {
        id: tf
        anchors.fill: parent; anchors.leftMargin: 6; anchors.rightMargin: 6
        text: lf.value
        placeholderText: "auto"
        placeholderTextColor: Theme.c.textSecondary
        color: Theme.c.text; font.family: Theme.monoFamily; font.pixelSize: 13
        background: null
        validator: RegularExpressionValidator { regularExpression: /^[a-zA-Z]{0,3}(,[a-zA-Z]{0,3})*$/ }
        onEditingFinished: if (text !== lf.value) lf.committed(text.toLowerCase())
    }
}
