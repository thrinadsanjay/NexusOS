import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusTasks.Backend

// Devices on the left (CPU, memory, each disk, network adapter and GPU, each with a sparkline),
// the selected one on the right: a 60-second graph and its figures.
Item {
    id: page
    property string current: "cpu"
    property bool perCore: false
    readonly property var p: Tasks.perf
    readonly property var devices: {
        const out = []
        if (!p.cpu) return out
        out.push({ key: "cpu", title: "CPU", icon: "cpu", value: Math.round(p.cpu.usage) + "%" + (p.cpu.freq ? "  " + (p.cpu.freq / 1000).toFixed(2) + " GHz" : ""), history: p.cpu.history, color: Theme.c.accent, max: 100 })
        out.push({ key: "memory", title: "Memory", icon: "memory", value: Tasks.bytes(p.memory.used) + " / " + Tasks.bytes(p.memory.total) + " (" + Math.round(p.memory.percent) + "%)", history: p.memory.history, color: Theme.c.violet, max: 100 })
        p.disks.forEach((d, i) => out.push({ key: "disk:" + d.name, title: "Disk " + i + " (" + d.name + ")", icon: "drive", value: d.type + "  " + Math.round(d.active) + "%", history: d.history, color: Theme.c.positive, max: 100, data: d }))
        p.networks.forEach(n => out.push({ key: "net:" + n.name, title: n.type, icon: n.type === "Wi-Fi" ? "wifi" : "ethernet", value: n.name + "  S: " + Tasks.bits(n.sent) + " R: " + Tasks.bits(n.recv), history: n.recvHistory, history2: n.sentHistory, color: Theme.c.warning, max: 0, data: n }))
        p.gpus.forEach((g, i) => out.push({ key: "gpu:" + g.id, title: "GPU " + i, icon: "gpu", value: g.name + (g.load !== null && g.load !== undefined ? "  " + Math.round(g.load) + "%" : ""), history: g.history, color: Theme.c.blue, max: 100, data: g }))
        return out
    }
    readonly property var sel: devices.find(d => d.key === current) || devices[0] || ({})
    function select(kind) {
        if (kind === "network") { const n = devices.find(d => d.key.startsWith("net:")); current = n ? n.key : "cpu" }
        else current = kind
    }

    property Component actions: Component {
        Button2 { text: "Run new task"; iconName: "plus"; flat: true; onClicked: runDialog.open() }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // ---------------------------------------------------------------- device list
        B.ScrollView {
            Layout.preferredWidth: 250
            Layout.fillHeight: true
            contentWidth: availableWidth
            clip: true
            ColumnLayout {
                width: 250
                spacing: 2
                Item { implicitHeight: 8 }
                Repeater {
                    model: page.devices
                    delegate: Rectangle {
                        id: tile
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.leftMargin: 8; Layout.rightMargin: 8
                        implicitHeight: 64
                        radius: 8
                        color: page.sel.key === modelData.key ? Theme.c.backgroundSecondary : ma.containsMouse ? Theme.c.surfaceElevated : "transparent"
                        RowLayout {
                            anchors.fill: parent
                            anchors.margins: 8
                            spacing: 10
                            Graph {
                                Layout.preferredWidth: 64; Layout.fillHeight: true
                                values: tile.modelData.history; values2: tile.modelData.history2 || []
                                maxValue: tile.modelData.max; lineColor: tile.modelData.color
                                grid: false
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                Text { text: tile.modelData.title; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.DemiBold; elide: Text.ElideRight; Layout.fillWidth: true }
                                Text { text: tile.modelData.value; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; elide: Text.ElideRight; Layout.fillWidth: true }
                            }
                        }
                        MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; onClicked: page.current = tile.modelData.key }
                    }
                }
            }
        }
        Rectangle { Layout.fillHeight: true; implicitWidth: 1; color: Theme.c.border }

        // ---------------------------------------------------------------- details
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.margins: 22
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                Text { text: page.sel.title || ""; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontDisplay; font.weight: Font.DemiBold }
                Item { Layout.fillWidth: true }
                Text {
                    Layout.maximumWidth: parent.width * 0.6
                    elide: Text.ElideRight
                    text: page.sel.key === "cpu" ? page.p.cpu.model
                        : page.sel.key === "memory" ? Tasks.bytes(page.p.memory.total)
                        : page.sel.data ? (page.sel.data.model || page.sel.data.name || "") : ""
                    color: Theme.c.text
                    font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Text {
                    text: page.sel.key === "cpu" ? "% Utilization over 60 seconds" : page.sel.key === "memory" ? "Memory usage"
                        : (page.sel.key || "").startsWith("disk:") ? "Active time" : (page.sel.key || "").startsWith("net:") ? "Throughput (receive, send dashed)" : "Utilization"
                    color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                }
                Item { Layout.fillWidth: true }
                Button2 {
                    visible: page.sel.key === "cpu"
                    flat: true; implicitHeight: 28
                    text: page.perCore ? "Overall utilization" : "Logical processors"
                    onClicked: page.perCore = !page.perCore
                }
                Text {
                    visible: page.sel.max === 0
                    text: page.sel.max === 0 ? Tasks.bits(Math.max(...(page.sel.history || [0]), ...(page.sel.history2 || [0])) * 1.15) : ""
                    color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                }
            }

            Graph {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 120
                visible: !(page.sel.key === "cpu" && page.perCore)
                values: page.sel.history || []
                values2: page.sel.history2 || []
                maxValue: page.sel.max === undefined ? 100 : page.sel.max
                lineColor: page.sel.color || Theme.c.accent
            }
            GridLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: page.sel.key === "cpu" && page.perCore
                columns: Math.ceil(Math.sqrt(page.p.cpu ? page.p.cpu.cores.length : 1))
                columnSpacing: 4; rowSpacing: 4
                Repeater {
                    model: page.p.cpu && page.perCore ? page.p.cpu.cores : []
                    Graph {
                        required property var modelData
                        Layout.fillWidth: true; Layout.fillHeight: true
                        values: modelData; lineColor: Theme.c.accent; grid: false
                    }
                }
            }

            // figures
            GridLayout {
                Layout.fillWidth: true
                Layout.topMargin: 8
                columns: 4
                columnSpacing: 36; rowSpacing: 10
                Repeater {
                    model: page.figures()
                    ColumnLayout {
                        required property var modelData
                        spacing: 0
                        Text { text: modelData[0]; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                        Text { text: modelData[1]; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle + 2; font.features: { "tnum": 1 } }
                    }
                }
            }
        }
    }

    function figures() {
        const s = sel, P = p
        if (!s.key || !P.cpu) return []
        if (s.key === "cpu") return [
            ["Utilization", Math.round(P.cpu.usage) + "%"],
            ["Speed", P.cpu.freq ? (P.cpu.freq / 1000).toFixed(2) + " GHz" : "—"],
            ["Processes", String(P.cpu.processes)],
            ["Threads", String(P.cpu.threads)],
            ["Up time", Tasks.duration(P.cpu.uptime)],
            ["Cores", String(P.cpu.physical)],
            ["Logical processors", String(P.cpu.logical)]]
        if (s.key === "memory") return [
            ["In use", Tasks.bytes(P.memory.used)],
            ["Available", Tasks.bytes(P.memory.available)],
            ["Cached", Tasks.bytes(P.memory.cached)],
            ["Swap", P.memory.swapTotal ? Tasks.bytes(P.memory.swapUsed) + " / " + Tasks.bytes(P.memory.swapTotal) : "Off"]]
        const d = s.data
        if (s.key.startsWith("disk:")) return [
            ["Active time", Math.round(d.active) + "%"],
            ["Read speed", Tasks.rate(d.read)],
            ["Write speed", Tasks.rate(d.write)],
            ["Capacity", Tasks.bytes(d.size)],
            ["Type", d.type]]
        if (s.key.startsWith("net:")) return [
            ["Send", Tasks.bits(d.sent)],
            ["Receive", Tasks.bits(d.recv)],
            ["Adapter", d.name],
            ["Link speed", d.speed ? (d.speed >= 1000 ? d.speed / 1000 + " Gbps" : d.speed + " Mbps") : "—"],
            ["IPv4 address", d.ipv4 || "—"],
            ["IPv6 address", d.ipv6 || "—"]]
        if (s.key.startsWith("gpu:")) return [
            ["Utilization", d.load !== null && d.load !== undefined ? Math.round(d.load) + "%" : "Not reported"],
            ["Memory", d.memTotal ? Tasks.bytes(d.memUsed) + " / " + Tasks.bytes(d.memTotal) : "—"],
            ["Temperature", d.temp ? Math.round(d.temp) + " °C" : "—"],
            ["Driver", d.driver || "—"]]
        return []
    }
}
