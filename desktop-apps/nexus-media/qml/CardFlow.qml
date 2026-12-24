import QtQuick
import NexusMedia

// A wrapping grid of MediaCards. detailFn(item) gives the line under the title.
Flow {
    id: flow
    property var items: []
    property var detailFn: item => item.length || ""
    property bool square: false
    property int maxRows: 0  // 0: all
    signal play(var item)
    width: parent ? parent.width : 800
    spacing: 18
    readonly property int perRow: Math.max(1, Math.floor((width + spacing) / (square ? 200 : 260)))
    readonly property int cardW: Math.floor((width - spacing * (perRow - 1)) / perRow)
    Repeater {
        model: flow.maxRows > 0 ? flow.items.slice(0, flow.perRow * flow.maxRows) : flow.items
        delegate: MediaCard {
            required property var modelData
            item: modelData
            cardWidth: flow.cardW
            square: flow.square
            detail: flow.detailFn(modelData)
            onPlay: flow.play(modelData)
        }
    }
}
