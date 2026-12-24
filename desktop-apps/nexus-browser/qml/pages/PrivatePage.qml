import QtQuick
import QtQuick.Controls.Basic as B
import NexusBrowser

Rectangle {
    id: page
    property var tab
    color: Theme.privateBackground
    gradient: Gradient {
        GradientStop { position: 0; color: Qt.tint(Theme.privateBackground, Qt.rgba(0.54, 0.44, 0.82, 0.14)) }
        GradientStop { position: 0.5; color: Theme.privateBackground }
    }
    Column {
        anchors.centerIn: parent
        width: Math.min(680, parent.width - 60)
        spacing: 18
        Rectangle {
            width: 96; height: 96; radius: 24; anchors.horizontalCenter: parent.horizontalCenter
            color: Qt.rgba(0.54, 0.44, 0.82, 0.2); border.color: Qt.rgba(0.54, 0.44, 0.82, 0.4)
            Icon { anchors.centerIn: parent; name: "mask"; size: 48; color: Theme.privateTint }
        }
        Text { anchors.horizontalCenter: parent.horizontalCenter; text: "Private window"; color: Theme.c.text; font.pixelSize: 30; font.weight: Font.Bold }
        Text {
            width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; lineHeight: 1.3
            text: "History, cookies and form data are deleted when you close this window. Downloads and bookmarks are kept. Your network and the sites you visit can still see your activity."
            color: Theme.c.textSecondary; font.pixelSize: 15
        }
        Rectangle {
            width: parent.width; height: 50; radius: 25
            color: Theme.c.surface; border.color: ps.activeFocus ? Theme.privateTint : Theme.c.border
            Icon { x: 20; anchors.verticalCenter: parent.verticalCenter; name: "search"; size: 18 }
            B.TextField {
                id: ps
                anchors.left: parent.left; anchors.leftMargin: 48; anchors.right: parent.right; anchors.rightMargin: 20; anchors.verticalCenter: parent.verticalCenter
                placeholderText: "Search privately with " + Browser.engineName; placeholderTextColor: Theme.c.textSecondary
                color: Theme.c.text; font.pixelSize: 15; background: null
                onAccepted: if (text.trim()) page.tab.win.go(text)
                Component.onCompleted: forceActiveFocus()
            }
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter; spacing: 10
            Repeater {
                model: [["Trackers", Browser.settings.block_trackers ? "always blocked" : "allowed"], ["Search", Browser.engineName], ["History", "not saved"]]
                delegate: Rectangle {
                    required property var modelData
                    width: chip.implicitWidth + 28; height: 34; radius: 17; color: "transparent"; border.color: Theme.c.border
                    Text { id: chip; anchors.centerIn: parent; textFormat: Text.StyledText; text: "<b>" + modelData[0] + '</b>  <font color="' + Theme.c.textSecondary + '">' + modelData[1] + "</font>"; color: Theme.c.text; font.pixelSize: 13 }
                }
            }
        }
    }
}
