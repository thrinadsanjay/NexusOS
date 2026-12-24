import QtQuick
import NexusSoftware

// Responsive grid of app cards (2–4 columns).
GridView {
    id: grid
    property int columns: Math.max(2, Math.min(4, Math.floor(width / 270)))
    cellWidth: Math.floor(width / columns)
    cellHeight: 144
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    delegate: Item {
        required property var modelData
        width: grid.cellWidth; height: grid.cellHeight
        AppCard { app: modelData; anchors.fill: parent; anchors.rightMargin: 16; anchors.bottomMargin: 16 }
    }
}
