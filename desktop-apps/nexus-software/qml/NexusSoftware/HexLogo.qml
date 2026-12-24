import QtQuick

// The Nexus Software hexagon mark.
Image {
    property int size: 30
    width: size; height: size
    sourceSize: Qt.size(size * 2, size * 2)
    source: typeof App !== "undefined" ? App.logo : ""
}
