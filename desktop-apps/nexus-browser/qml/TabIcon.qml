import QtQuick
import NexusBrowser

// A tab's icon: spinner while loading, the page icon for internal pages, else the favicon.
Item {
    id: ti
    property var tab: null
    property bool isPrivate: false
    property int size: 16
    width: size; height: size
    readonly property string page: tab && tab.internal ? tab.internalPage : ""
    Favicon { anchors.fill: parent; size: ti.size; visible: !!ti.tab && !ti.tab.loading && !ti.tab.internal; source: ti.tab ? ti.tab.icon : ""; title: ti.tab ? ti.tab.title : ""; url: ti.tab ? ti.tab.address : "" }
    Icon {
        anchors.fill: parent; visible: ti.page !== ""; size: ti.size
        name: ({ settings: "gear", history: "history", downloads: "download", bookmarks: "bookmarks" })[ti.page] || (ti.isPrivate ? "mask" : "globe")
        color: ti.isPrivate ? Theme.privateTint : Theme.c.accent
    }
    Rectangle {
        anchors.fill: parent; visible: !!ti.tab && ti.tab.loading
        radius: width / 2; color: "transparent"; border.width: 2; border.color: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.25)
        Rectangle { width: 4; height: 4; radius: 2; color: Theme.c.accent; x: (parent.width - width) / 2; y: 0 }
        RotationAnimation on rotation { from: 0; to: 360; duration: 800; loops: Animation.Infinite; running: !!ti.tab && ti.tab.loading }
    }
}
