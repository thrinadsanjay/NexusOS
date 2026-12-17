/*
 * Launcher settings: which shortcuts this rail shows and in which order, and any installed
 * application added to it ("app:<desktop id>").
 */
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM
import org.kde.plasma.plasma5support as P5Support

KCM.SimpleKCM {
    id: page
    property var cfg_items: []
    property var cfg_itemsDefault: []
    property var cfg_hiddenItems: []
    property var cfg_hiddenItemsDefault: []
    property bool cfg_showRunning
    property bool cfg_showRunningDefault
    property var cfg_runningSkip: []
    property var cfg_runningSkipDefault: []
    readonly property var names: ({
        logo: i18n("NexusOS (Command Center)"), home: i18n("Show Desktop"), files: i18n("Nexus Vault (files)"), terminal: i18n("Nexus Shell (terminal)"),
        containers: i18n("Containers"), vms: i18n("Virtual Machines"), cloud: i18n("Cloud Platform"), ai: i18n("AI Assistant"),
        browser: i18n("Nexus Navigator (web browser)"), editor: i18n("Nexus Forge (text editor)"), monitor: i18n("Nexus Pulse (system monitor)"), settings: i18n("Nexus Control (settings)"),
        more: i18n("All shortcuts (expand)")
    })
    readonly property var all: Object.keys(names)
    readonly property var appIdPattern: /^[A-Za-z0-9][A-Za-z0-9._-]{0,200}$/
    property var apps: []          // installed applications: { id, name, icon }, sorted by name
    property var appById: ({})
    property string filter: ""

    function label(id) {
        if (id.startsWith("app:")) { const a = appById[id.slice(4)]; return a ? a.name : id.slice(4) }
        return names[id] || id
    }
    function move(id, delta) {
        const list = cfg_items.slice()
        const i = list.indexOf(id), j = i + delta
        if (i < 0 || j < 0 || j >= list.length) return
        list.splice(i, 1); list.splice(j, 0, id)
        cfg_items = list
    }
    function setShown(id, shown) {
        let list = cfg_items.slice()
        if (shown && list.indexOf(id) < 0) {
            const more = list.indexOf("more")   // keep "All shortcuts" last
            if (more >= 0) list.splice(more, 0, id); else list.push(id)
        }
        if (!shown) list = list.filter(x => x !== id)
        cfg_items = list
    }

    // Installed applications from the XDG data dirs (visible .desktop files: Name and Icon).
    // A fixed command: nothing typed in this page is executed.
    P5Support.DataSource {
        id: exec
        engine: "executable"
        connectedSources: []
        onNewData: (source, data) => {
            disconnectSource(source)
            const seen = {}, list = []
            for (const line of (data["stdout"] || "").split("\n")) {
                const parts = line.split("|")
                if (parts.length < 3 || !page.appIdPattern.test(parts[0]) || seen[parts[0]]) continue
                seen[parts[0]] = true
                // id|Name|Icon: the id has no "|", the icon is the last field, the name may contain "|"
                list.push({ id: parts[0], name: parts.slice(1, -1).join("|"), icon: parts[parts.length - 1] || "application-x-executable" })
            }
            list.sort((a, b) => a.name.localeCompare(b.name))
            const byId = {}
            for (const a of list) byId[a.id] = a
            page.appById = byId
            page.apps = list
        }
    }
    Component.onCompleted: exec.connectSource(
        `for d in "\${XDG_DATA_HOME:-$HOME/.local/share}" $(echo "\${XDG_DATA_DIRS:-/usr/local/share:/usr/share}" | tr : " "); do `
        + `ls "$d"/applications/*.desktop 2>/dev/null; done | tr "\\n" "\\0" | xargs -0 -r awk -F= '`
        + `function flush() { if (id != "" && !h && n != "") print id "|" n "|" ic } `
        + `FNR == 1 { flush(); id = FILENAME; sub(/.*\\//, "", id); sub(/\\.desktop$/, "", id); n = ""; ic = ""; h = 0; g = "" } `
        + `/^\\[/ { g = $0; next } `
        + `g == "[Desktop Entry]" { if ($1 == "Name" && n == "") n = substr($0, 6); else if ($1 == "Icon" && ic == "") ic = substr($0, 6); `
        + `else if ($0 == "NoDisplay=true" || $0 == "Hidden=true" || $0 == "Type=Link") h = 1 } `
        + `END { flush() }'`)

    ColumnLayout {
        Kirigami.Heading { level: 4; text: i18n("On the panel") }
        QQC2.Label { Layout.fillWidth: true; wrapMode: Text.Wrap; opacity: 0.75; text: i18n("Ticked shortcuts are shown in this order. Shortcuts for tools that are not installed stay hidden until they are.") }
        Repeater {
            model: page.cfg_items.concat(page.all.filter(id => page.cfg_items.indexOf(id) < 0))
            RowLayout {
                required property string modelData
                readonly property bool app: modelData.startsWith("app:")
                Kirigami.Icon {
                    visible: parent.app
                    source: parent.app && page.appById[modelData.slice(4)] ? page.appById[modelData.slice(4)].icon : ""
                    implicitWidth: Kirigami.Units.iconSizes.small; implicitHeight: implicitWidth
                }
                QQC2.CheckBox { checked: page.cfg_items.indexOf(modelData) >= 0; text: page.label(modelData); Layout.fillWidth: true; onToggled: page.setShown(modelData, checked) }
                QQC2.ToolButton { icon.name: "go-up"; enabled: page.cfg_items.indexOf(modelData) > 0; onClicked: page.move(modelData, -1); QQC2.ToolTip.text: i18n("Move up"); QQC2.ToolTip.visible: hovered }
                QQC2.ToolButton { icon.name: "go-down"; enabled: page.cfg_items.indexOf(modelData) >= 0 && page.cfg_items.indexOf(modelData) < page.cfg_items.length - 1; onClicked: page.move(modelData, 1); QQC2.ToolTip.text: i18n("Move down"); QQC2.ToolTip.visible: hovered }
                QQC2.ToolButton { visible: parent.app; icon.name: "list-remove"; onClicked: page.setShown(modelData, false); QQC2.ToolTip.text: i18n("Remove"); QQC2.ToolTip.visible: hovered }
            }
        }

        Kirigami.Heading { level: 4; text: i18n("Open applications"); Layout.topMargin: Kirigami.Units.largeSpacing }
        QQC2.CheckBox {
            text: i18n("Show open applications that have no shortcut")
            checked: page.cfg_showRunning
            onToggled: page.cfg_showRunning = checked
        }
        QQC2.Label { Layout.fillWidth: true; wrapMode: Text.Wrap; opacity: 0.75; text: i18n("They appear under the shortcuts with a window count. Hover any running application to see its windows; right-click to keep it on the panel.") }

        Kirigami.Heading { level: 4; text: i18n("Add an application"); Layout.topMargin: Kirigami.Units.largeSpacing }
        Kirigami.SearchField {
            Layout.fillWidth: true
            placeholderText: i18n("Search installed applications…")
            onTextChanged: page.filter = text.toLowerCase()
        }
        QQC2.Label { visible: page.apps.length === 0; text: i18n("Loading applications…"); opacity: 0.75 }
        Repeater {
            model: page.apps.filter(a => page.cfg_items.indexOf("app:" + a.id) < 0
                                         && (page.filter === "" || a.name.toLowerCase().indexOf(page.filter) >= 0 || a.id.toLowerCase().indexOf(page.filter) >= 0))
                            .slice(0, page.filter === "" ? 40 : 200)
            RowLayout {
                required property var modelData
                Kirigami.Icon { source: modelData.icon; implicitWidth: Kirigami.Units.iconSizes.small; implicitHeight: implicitWidth }
                QQC2.Label { text: modelData.name; Layout.fillWidth: true; elide: Text.ElideRight }
                QQC2.Button { text: i18n("Add"); icon.name: "list-add"; onClicked: page.setShown("app:" + modelData.id, true) }
            }
        }
    }
}
