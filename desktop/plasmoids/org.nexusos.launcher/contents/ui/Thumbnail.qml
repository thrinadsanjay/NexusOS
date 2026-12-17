/*
 * Live picture of one window (Wayland): KWin streams the window through PipeWire on request.
 * Loaded by WindowPreviews through a Loader, so a system without the PipeWire QML module
 * still shows the application icon instead of failing the whole launcher.
 */
import QtQuick
import org.kde.pipewire as PipeWire
import org.kde.taskmanager as TaskManager

PipeWire.PipeWireSourceItem {
    id: thumb
    property string uuid
    readonly property bool ready: nodeId > 0
    nodeId: request.nodeId
    visible: ready

    TaskManager.ScreencastingRequest {
        id: request
        uuid: thumb.uuid
    }
}
