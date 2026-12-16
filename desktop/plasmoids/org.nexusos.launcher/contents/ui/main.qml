/*
 * NexusOS launcher rail (Plasma 6 applet).
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Icon-only shortcuts in a vertical panel: hover for the name, click to start (or bring the
 * running window forward), a dot marks running applications (TaskManager model). Optional
 * tools appear only when installed: an entry is shown when one of its .desktop files exists
 * and its TryExec program is present (checked at start-up and every few minutes).
 * The "more" entry opens the expanded launcher: every shortcut with its name and description.
 * Any installed application can be added ("app:<desktop id>" in the items list): right-click an
 * icon for "Add application…" or "Remove from panel", or use the applet settings.
 */
import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as P5Support
import org.kde.taskmanager as TaskManager
import org.kde.kirigami as Kirigami

PlasmoidItem {
    id: root

    readonly property var cfg: Plasmoid.configuration
    preferredRepresentation: compactRepresentation
    compactRepresentation: Rail {}
    fullRepresentation: Expanded {}
    Plasmoid.icon: "nexusos"
    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground

    // ------------------------------------------------------------------ catalogue
    // desktop: candidate .desktop ids (first installed wins); action: built-in behaviour.
    readonly property var catalogue: ({
        logo: { title: i18n("Nexus Command Center"), description: i18n("System administration and status"), icon: "nexusos", logo: true, desktop: ["org.nexusos.CommandCenter"] },
        home: { title: i18n("Show Desktop"), description: i18n("Minimise all windows (press again to restore)"), icon: "home", action: "desktop" },
        files: { title: i18n("Nexus Vault"), description: i18n("Files and folders"), icon: "files", desktop: ["org.kde.dolphin"] },
        terminal: { title: i18n("Nexus Shell"), description: i18n("Terminal"), icon: "terminal", desktop: ["org.kde.konsole"] },
        containers: { title: i18n("Containers"), description: i18n("Docker and Podman in the Command Center"), icon: "containers", desktop: ["org.nexusos.containers"] },
        vms: { title: i18n("Virtual Machines"), description: i18n("Virtual Machine Manager"), icon: "vms", desktop: ["virt-manager", "org.virt_manager.virt-manager", "org.gnome.Boxes"] },
        cloud: { title: i18n("Cloud Platform"), description: i18n("Nexus applications and gateway"), icon: "cloud", desktop: ["org.nexusos.cloud"] },
        ai: { title: i18n("AI Assistant"), description: i18n("Local models with Ollama"), icon: "ai", desktop: ["org.nexusos.ai-assistant"] },
        browser: { title: i18n("Nexus Navigator"), description: i18n("Web browser"), icon: "browser", desktop: ["firefox", "org.mozilla.firefox", "chromium", "org.kde.falkon"] },
        editor: { title: i18n("Nexus Forge"), description: i18n("Text and code editor"), icon: "editor", desktop: ["org.kde.kate"] },
        monitor: { title: i18n("Nexus Pulse"), description: i18n("Processes and resources"), icon: "monitor", desktop: ["org.kde.plasma-systemmonitor"] },
        settings: { title: i18n("Nexus Control"), description: i18n("System settings"), icon: "settings", desktop: ["systemsettings"] },
        more: { title: i18n("All shortcuts"), description: i18n("Show every shortcut with its name"), icon: "more", action: "expand" }
    })
    readonly property var allIds: Object.keys(catalogue)
    property var installed: ({})   // id -> resolved desktop id ("" = not installed)
    property var apps: ({})        // "app:<desktop id>" -> { title, description, icon, app: true } from its .desktop file
    readonly property var visibleItems: (cfg.items || []).filter(id => entry(id) && (cfg.hiddenItems || []).indexOf(id) < 0 && isAvailable(id))
    // Added applications: desktop ids are file names, so only these characters are accepted.
    readonly property var appIdPattern: /^app:[A-Za-z0-9][A-Za-z0-9._-]{0,200}$/
    function isApp(id) { return appIdPattern.test(id) }
    function entry(id) { return catalogue[id] || apps[id] }
    function isAvailable(id) {
        const e = entry(id)
        return !!e && (!!e.action || !!installed[id])
    }
    function iconSource(id) {
        const e = entry(id)
        return e.logo || e.app ? e.icon : Qt.resolvedUrl("../icons/" + e.icon + ".svg")
    }
    function isMask(id) { const e = entry(id); return !!e && !e.logo && !e.app }
    // add / remove (right-click menu and settings write the same list)
    function removeItem(id) { cfg.items = (cfg.items || []).filter(x => x !== id) }
    function moveItem(id, delta) {
        const list = (cfg.items || []).slice()
        const i = list.indexOf(id), j = i + delta
        if (i < 0 || j < 0 || j >= list.length) return
        list.splice(i, 1); list.splice(j, 0, id)
        cfg.items = list
    }
    function openSettings() { Plasmoid.internalAction("configure").trigger() }

    // ------------------------------------------------------------------ availability (desktop file + TryExec)
    Component.onCompleted: refreshInstalled()
    Connections {   // an application added or removed: look up its .desktop file again
        target: Plasmoid.configuration
        function onValueChanged(key, value) { if (key === "items") root.refreshInstalled() }
    }
    Timer { interval: 5 * 60 * 1000; running: true; repeat: true; onTriggered: root.refreshInstalled() }
    function refreshInstalled() {
        const pairs = []
        for (const id of allIds) for (const d of (catalogue[id].desktop || [])) pairs.push(id + "=" + d)
        for (const id of (cfg.items || [])) if (isApp(id)) pairs.push(id + "=" + id.slice(4))
        if (pairs.length === 0) return
        // Shell reads only .desktop files from the XDG data dirs; ids come from the catalogue above
        // or are added applications checked against appIdPattern (no quotes, spaces or $).
        // Added applications also report their name and icon: "meta:<id>=<Name>|<Icon>".
        const script = 'for p in ' + pairs.join(" ") + '; do id=${p%%=*}; d=${p#*=}; '
            + 'for dir in "${XDG_DATA_HOME:-$HOME/.local/share}" $(echo "${XDG_DATA_DIRS:-/usr/local/share:/usr/share}" | tr : " "); do '
            + 'f="$dir/applications/$d.desktop"; [ -f "$f" ] || continue; '
            + 't=$(sed -n "s/^TryExec=//p" "$f" | head -1); '
            + 'if [ -z "$t" ] || command -v "$t" >/dev/null 2>&1; then echo "$id=$d"; '
            + 'case $id in app:*) echo "meta:$id=$(sed -n "s/^Name=//p" "$f" | head -1)|$(sed -n "s/^Icon=//p" "$f" | head -1)";; esac; fi; '
            + 'break; done; done'
        run("installed", script)
    }

    // ------------------------------------------------------------------ running applications
    TaskManager.TasksModel {
        id: tasks
        groupMode: TaskManager.TasksModel.GroupApplications
        filterByVirtualDesktop: false
        filterByScreen: false
        filterByActivity: false
        filterNotMinimized: false
        onCountChanged: root.refreshRunning()
        onDataChanged: root.refreshRunning()
    }
    property var running: ({})   // desktop id -> { row, active }
    function refreshRunning() {
        const out = {}
        for (let i = 0; i < tasks.count; i++) {
            const idx = tasks.makeModelIndex(i)
            if (tasks.data(idx, TaskManager.AbstractTasksModel.IsLauncher)) continue
            const appId = String(tasks.data(idx, TaskManager.AbstractTasksModel.AppId) || "").replace(/\.desktop$/, "")
            if (appId) out[appId] = { row: i, active: !!tasks.data(idx, TaskManager.AbstractTasksModel.IsActive) }
        }
        running = out
    }
    function runningOf(id) { return installed[id] ? running[installed[id]] : undefined }

    // ------------------------------------------------------------------ actions
    function activate(id) {
        const e = entry(id)
        if (e.action === "desktop") { run("launch", "qdbus6 org.kde.kglobalaccel /component/kwin org.kde.kglobalaccel.Component.invokeShortcut 'Show Desktop'"); return }
        if (e.action === "expand") { root.expanded = !root.expanded; return }
        const r = runningOf(id)
        if (r) { tasks.requestActivate(tasks.makeModelIndex(r.row)); root.expanded = false; return }
        launch(id)
    }
    function launch(id) {
        const d = installed[id]
        if (!d) return
        // kioclient runs the .desktop file like the Plasma menu does; gtk-launch is the fallback.
        // Not kstart: in Plasma 6.6 "kstart --application" hangs with 'No such service ""' and
        // starts nothing (Terminal and Files never opened). setsid -f detaches the application
        // from the executable data source.
        run("launch", 'd=' + d + '; for dir in "${XDG_DATA_HOME:-$HOME/.local/share}" '
            + '$(echo "${XDG_DATA_DIRS:-/usr/local/share:/usr/share}" | tr : " "); do '
            + 'f="$dir/applications/$d.desktop"; '
            + 'if [ -f "$f" ]; then setsid -f kioclient exec "$f" >/dev/null 2>&1; exit 0; fi; done; '
            + 'setsid -f gtk-launch "$d" >/dev/null 2>&1')
        root.expanded = false
    }

    P5Support.DataSource {
        id: exec
        engine: "executable"
        connectedSources: []
        property var tags: ({})
        onNewData: (source, data) => {
            const tag = tags[source]
            delete tags[source]
            disconnectSource(source)
            if (tag === "installed") {
                const map = {}
                const apps = {}
                for (const line of (data["stdout"] || "").split("\n")) {
                    const eq = line.indexOf("=")
                    if (eq <= 0) continue
                    const key = line.slice(0, eq), value = line.slice(eq + 1)
                    if (key.startsWith("meta:")) {
                        const id = key.slice(5), bar = value.lastIndexOf("|")
                        const name = bar >= 0 ? value.slice(0, bar) : value
                        apps[id] = { title: name || id.slice(4), description: i18n("Application"), icon: (bar >= 0 ? value.slice(bar + 1) : "") || "application-x-executable", app: true }
                    } else if (!map[key]) map[key] = value
                }
                root.apps = apps
                root.installed = map
                root.refreshRunning()
            }
        }
    }
    // Commands are built from the fixed catalogue above; nothing typed by the user is executed.
    function run(tag, cmd) {
        const unique = cmd + " #" + Date.now() + Math.random()
        exec.tags[unique] = tag
        exec.connectSource(unique)
    }
}
