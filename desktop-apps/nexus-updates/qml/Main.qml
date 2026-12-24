import QtQuick
import QtQuick.Controls.Basic
import NexusSoftware

ApplicationWindow {
    id: window
    width: 1280; height: 820
    minimumWidth: 900; minimumHeight: 600
    visible: true
    title: "Nexus Updates"
    color: Theme.c.background
    font.family: Theme.fontFamily

    property alias view: uv.view
    UpdatesView { id: uv; anchors.fill: parent }
}
