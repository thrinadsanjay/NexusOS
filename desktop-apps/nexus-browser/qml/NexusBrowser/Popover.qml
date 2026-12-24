import QtQuick
import QtQuick.Controls.Basic as B

B.Popup {
    id: pop
    padding: 14
    modal: false
    focus: true
    closePolicy: B.Popup.CloseOnEscape | B.Popup.CloseOnPressOutside
    background: Rectangle {
        radius: 14
        color: Theme.c.popup
        border.color: Theme.c.border
    }
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.animationMs } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 90 } }
}
