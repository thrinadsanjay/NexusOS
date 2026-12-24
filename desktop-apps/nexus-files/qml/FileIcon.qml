import QtQuick

// A file's thumbnail when it has one, else its icon from the icon theme (or a drawn one).
Item {
    id: fi
    property string icon: ""
    property string generic: ""
    property string name: ""
    property string path: ""
    property string mime: ""
    property bool thumb: false
    property int size: 20
    implicitWidth: size; implicitHeight: size
    readonly property string ext: { var i = name.lastIndexOf("."); return i > 0 && i > name.length - 6 ? name.slice(i + 1) : "" }
    readonly property bool showThumb: th.status === Image.Ready && th.implicitWidth > 1
    Image {
        anchors.fill: parent
        visible: !fi.showThumb
        asynchronous: true
        smooth: true
        sourceSize: Qt.size(fi.size * 2, fi.size * 2)
        source: "image://icon/" + encodeURIComponent(fi.icon + "|" + fi.generic + "|" + fi.ext)
    }
    Image {
        id: th
        anchors.fill: parent
        visible: fi.showThumb
        asynchronous: true
        smooth: true
        fillMode: Image.PreserveAspectFit
        sourceSize: Qt.size(fi.size > 96 ? 256 : 128, fi.size > 96 ? 256 : 128)
        source: fi.thumb && fi.size >= 32 ? "image://thumb/" + encodeURIComponent(fi.mime + "|" + fi.path) : ""
    }
}
