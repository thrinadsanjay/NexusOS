import QtQuick
import NexusBrowser

Item {
    id: row
    property var d: ({})
    function size(n) {
        const u = ["B", "KB", "MB", "GB"]; let i = 0
        while (n >= 1000 && i < 3) { n /= 1000; i++ }
        return (i ? n.toFixed(n < 10 ? 1 : 0) : n) + " " + u[i]
    }
    function detail(d) {
        if (d.state === "progress") {
            const left = d.speed > 0 && d.total > 0 ? Math.round((d.total - d.received) / d.speed) : -1
            return size(d.received) + (d.total ? " of " + size(d.total) : "") + (d.speed > 0 ? " · " + size(d.speed) + "/s" : "") + (left >= 0 ? " · " + (left < 90 ? left + " s" : Math.round(left / 60) + " min") + " left" : "")
        }
        if (d.state === "held") return d.risk
        if (d.state === "done") return d.exists ? size(d.received) + " · done" : "Moved or deleted"
        return d.state === "cancelled" ? "Cancelled" : d.state === "discarded" ? "Discarded" : "Failed" + (d.error ? ": " + d.error : "")
    }
    height: col.implicitHeight + 12
    Icon {
        y: 4
        name: row.d.state === "held" ? "warning" : row.d.state === "progress" ? "download" : "file"
        color: row.d.state === "held" ? Theme.c.warning : row.d.state === "progress" ? Theme.c.accent : Theme.c.textSecondary
        size: 20
    }
    Column {
        id: col
        x: 34; width: parent.width - 34 - actions.width - 8; spacing: 4
        Text { width: parent.width; text: row.d.name; elide: Text.ElideMiddle; color: row.d.exists === false && row.d.state === "done" ? Theme.c.textSecondary : Theme.c.text; font.pixelSize: 14; font.weight: Font.DemiBold; font.strikeout: row.d.exists === false && row.d.state === "done" }
        Rectangle {
            visible: row.d.state === "progress"
            width: parent.width; height: 4; radius: 2; color: Theme.c.border
            Rectangle { height: parent.height; radius: 2; color: Theme.c.accent; width: row.d.total ? parent.width * row.d.received / row.d.total : parent.width * 0.3 }
        }
        Text { width: parent.width; wrapMode: Text.Wrap; text: row.detail(row.d); color: row.d.state === "held" ? Theme.c.warning : Theme.c.textSecondary; font.pixelSize: 12 }
    }
    Row {
        id: actions
        anchors.right: parent.right; y: 2; spacing: 4
        Button2 { visible: row.d.state === "held"; implicitHeight: 30; text: "Keep"; onClicked: Browser.keepDownload(row.d.id) }
        IconButton { visible: row.d.state === "held"; implicitWidth: 30; implicitHeight: 30; iconSize: 15; iconName: "trash"; tip: "Discard"; onClicked: Browser.discardDownload(row.d.id) }
        IconButton { visible: row.d.state === "progress"; implicitWidth: 30; implicitHeight: 30; iconSize: 15; iconName: "close"; tip: "Cancel"; onClicked: Browser.cancelDownload(row.d.id) }
        IconButton { visible: row.d.state === "done" && row.d.exists !== false; implicitWidth: 30; implicitHeight: 30; iconSize: 15; iconName: "external"; tip: "Open"; onClicked: Browser.openDownload(row.d.id) }
        IconButton { visible: row.d.state === "done" && row.d.exists !== false; implicitWidth: 30; implicitHeight: 30; iconSize: 15; iconName: "folder"; tip: "Show in folder"; onClicked: Browser.showDownload(row.d.id) }
    }
}
