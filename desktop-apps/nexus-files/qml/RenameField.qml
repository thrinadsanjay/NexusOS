import QtQuick
import NexusSoftware

// The name being edited in place: Enter keeps it, Esc cancels; the extension isn't selected.
Field {
    id: rf
    property Item pane
    property string path
    property string name
    property bool isDir
    implicitHeight: 28
    onVisibleChanged: {
        if (!visible) return
        text = name
        pane.renameText = name
        forceActiveFocus()
        var dot = name.lastIndexOf(".")
        select(0, isDir || dot <= 0 ? name.length : dot)
    }
    onTextEdited: pane.renameText = text
    Keys.onReturnPressed: pane.commitRename()
    Keys.onEnterPressed: pane.commitRename()
    Keys.onEscapePressed: pane.cancelRename()
    onActiveFocusChanged: if (!activeFocus && visible && pane.renaming === path) pane.commitRename()
}
