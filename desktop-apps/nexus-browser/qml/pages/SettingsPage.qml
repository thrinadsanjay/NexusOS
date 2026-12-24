import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Dialogs
import NexusBrowser

Rectangle {
    id: page
    property var tab
    property string section: ""
    readonly property string current: section || "general"
    color: Theme.c.background
    readonly property var s: Browser.settings
    function set(k, v) { Browser.setSetting(k, v) }
    readonly property var sections: [
        { id: "general", label: "General", icon: "gear" },
        { id: "appearance", label: "Appearance", icon: "palette" },
        { id: "privacy", label: "Privacy & security", icon: "shield" },
        { id: "search", label: "Search", icon: "search" },
        { id: "passwords", label: "Passwords", icon: "key" },
        { id: "downloads", label: "Downloads", icon: "download" },
        { id: "sites", label: "Site permissions", icon: "globe" },
        { id: "languages", label: "Languages", icon: "languages" },
        { id: "import", label: "Import data", icon: "import" },
        { id: "about", label: "About", icon: "info" }]
    function go(id) { tab.navigate("nexus://settings/" + id) }

    FileDialog { id: csvDialog; title: "Passwords exported from another browser"; nameFilters: ["CSV files (*.csv)"]; onAccepted: Browser.importPasswordsCsv(selectedFile.toString()) }
    FolderDialog { id: folderDialog; title: "Save downloads to"; onAccepted: page.set("download_dir", decodeURIComponent(selectedFolder.toString().replace(/^file:\/\//, ""))) }

    // ---- sidebar ----
    Rectangle {
        id: side
        width: 250; height: parent.height
        color: Theme.c.chrome
        Column {
            x: 14; y: 22; width: parent.width - 28; spacing: 2
            Text { leftPadding: 8; bottomPadding: 14; text: "Settings"; color: Theme.c.text; font.pixelSize: 22; font.weight: Font.Bold }
            Rectangle {
                width: parent.width; height: 36; radius: 18; color: Theme.c.field; border.color: Theme.c.border
                Icon { x: 12; anchors.verticalCenter: parent.verticalCenter; name: "search"; size: 15 }
                B.TextField { id: filter; x: 34; width: parent.width - 44; anchors.verticalCenter: parent.verticalCenter; background: null; color: Theme.c.text; font.pixelSize: 13
                    placeholderText: "Find a setting"; placeholderTextColor: Theme.c.textSecondary
                    onAccepted: { const t = text.toLowerCase(); const hit = page.sections.find(x => x.label.toLowerCase().includes(t)) || page.findSetting(t); if (hit) page.go(hit.id) } }
            }
            Item { width: 1; height: 10 }
            Repeater {
                model: page.sections
                delegate: Rectangle {
                    required property var modelData
                    width: parent.width; height: 38; radius: 9
                    color: page.current === modelData.id ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.16) : (sma.containsMouse ? Qt.rgba(0.5, 0.5, 0.5, 0.1) : "transparent")
                    Icon { x: 12; anchors.verticalCenter: parent.verticalCenter; name: modelData.icon; size: 17; color: page.current === modelData.id ? Theme.c.accent : Theme.c.textSecondary }
                    Text { x: 42; anchors.verticalCenter: parent.verticalCenter; text: modelData.label; color: page.current === modelData.id ? Theme.c.accent : Theme.c.text; font.pixelSize: 14; font.weight: page.current === modelData.id ? Font.DemiBold : Font.Normal }
                    MouseArea { id: sma; anchors.fill: parent; hoverEnabled: true; onClicked: page.go(modelData.id) }
                }
            }
        }
    }
    function findSetting(t) {
        const words = { appearance: ["theme", "dark", "light", "accent", "colour", "color", "tab", "zoom", "font", "compact", "bookmarks bar"],
                        privacy: ["tracker", "ads", "cookie", "https", "clear", "history", "track", "javascript"],
                        search: ["engine", "google", "duckduckgo", "bing"], passwords: ["password", "wallet", "login"],
                        downloads: ["download", "folder"], sites: ["camera", "microphone", "location", "notification", "popup", "permission"],
                        languages: ["language", "spell"], import: ["firefox", "chrome", "falkon", "import"], general: ["startup", "default", "session"] }
        for (const k in words) if (words[k].some(w => w.includes(t) || t.includes(w))) return { id: k }
        return null
    }

    // ---- content ----
    B.ScrollView {
        id: scroller
        anchors.left: side.right; anchors.right: parent.right; height: parent.height
        contentWidth: availableWidth
        Column {
            width: Math.min(760, scroller.width - 80)
            x: Math.max(40, (scroller.width - width) / 2)
            topPadding: 30; bottomPadding: 40; spacing: 18
            Text { text: page.sections.find(x => x.id === page.current).label; color: Theme.c.text; font.pixelSize: 24; font.weight: Font.Bold }
            Loader { width: parent.width; sourceComponent: ({ general: general, appearance: appearance, privacy: privacy, search: search, passwords: passwords, downloads: downloads, sites: sites, languages: languages, import: importing, about: about })[page.current] }
        }
    }

    // ================= sections =================
    Component {
        id: general
        Column {
            spacing: 18
            Card {
                SettingRow { label: "On startup"
                    Segmented { model: [{ value: "restore", label: "Continue where you left off" }, { value: "newtab", label: "Open a new tab" }]; value: page.s.startup; onPicked: v => page.set("startup", v) } }
                SettingRow { label: "Default browser"; hint: Browser.isDefault ? "Nexus Browser opens your links" : "Links open in another browser"
                    Button2 { visible: !Browser.isDefault; text: "Make default"; primary: true; onClicked: Browser.makeDefault() }
                    Text { visible: Browser.isDefault; text: "✓ Default"; color: Theme.c.positive; font.pixelSize: 14; font.weight: Font.DemiBold } }
                SettingRow { label: "Nexus Applications on the new tab page"; hint: "Shows the apps you run in Command Center"
                    Toggle { checked: page.s.show_nexus_apps; onToggled: on => page.set("show_nexus_apps", on) } }
            }
        }
    }
    Component {
        id: appearance
        Column {
            spacing: 18
            Card {
                title: "Theme"
                Item { width: parent.width; height: 8 }
                Row {
                    spacing: 12
                    Repeater {
                        model: [{ v: "system", l: "Follow NexusOS", bg: "#10181C", fg: "#1A252B", ac: "#31C6BD", split: true },
                                { v: "dark", l: "Dark", bg: "#10181C", fg: "#1A252B", ac: "#31C6BD" },
                                { v: "light", l: "Light", bg: "#F3F6F7", fg: "#FFFFFF", ac: "#1E9E96" },
                                { v: "contrast", l: "High contrast", bg: "#000000", fg: "#000000", ac: "#FFFF00" }]
                        delegate: Column {
                            required property var modelData
                            spacing: 8
                            Rectangle {
                                width: 150; height: 92; radius: 12; clip: true
                                color: modelData.bg
                                border.width: page.s.theme === modelData.v ? 2 : 1
                                border.color: page.s.theme === modelData.v ? Theme.c.accent : Theme.c.border
                                Rectangle { visible: !!modelData.split; anchors.right: parent.right; width: parent.width / 2; height: parent.height; radius: 12; color: "#F3F6F7" }
                                Rectangle { x: 12; y: 12; width: 126; height: 14; radius: 7; color: modelData.fg; border.color: modelData.v === "contrast" ? "#FFFFFF" : "transparent" }
                                Rectangle { x: 12; y: 36; width: 70; height: 8; radius: 4; color: modelData.ac }
                                Rectangle { x: 12; y: 52; width: 100; height: 8; radius: 4; color: modelData.v === "light" ? "#C9D3D6" : "#3A474D" }
                                Rectangle { x: 12; y: 66; width: 84; height: 8; radius: 4; color: modelData.v === "light" ? "#C9D3D6" : "#3A474D" }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: page.set("theme", modelData.v) }
                            }
                            Text { text: modelData.l; color: page.s.theme === modelData.v ? Theme.c.accent : Theme.c.text; font.pixelSize: 13; font.weight: page.s.theme === modelData.v ? Font.DemiBold : Font.Normal }
                        }
                    }
                }
                Item { width: parent.width; height: 12 }
                SettingRow { label: "Accent colour"
                    Row { spacing: 8
                        Repeater { model: Browser.accents
                            delegate: Rectangle { required property string modelData; width: 26; height: 26; radius: 13; color: modelData
                                border.width: page.s.accent.toLowerCase() === modelData.toLowerCase() ? 3 : 0; border.color: Theme.c.text
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: page.set("accent", parent.modelData) } } } } }
                SettingRow { label: "Dark pages"; hint: "Darken sites that have no dark theme"
                    Toggle { checked: page.s.dark_pages; onToggled: on => page.set("dark_pages", on) } }
            }
            Card {
                title: "Layout"
                SettingRow { label: "Tabs"
                    Segmented { model: [{ value: "horizontal", label: "Top" }, { value: "vertical", label: "Side" }]; value: page.s.tab_layout; onPicked: v => page.set("tab_layout", v) } }
                SettingRow { label: "Bookmarks bar"
                    Segmented { model: [{ value: "never", label: "Never" }, { value: "newtab", label: "New tab" }, { value: "always", label: "Always" }]; value: page.s.bookmarks_bar; onPicked: v => page.set("bookmarks_bar", v) } }
                SettingRow { label: "Compact toolbar"; hint: "Smaller tabs and buttons"
                    Toggle { checked: page.s.compact; onToggled: on => page.set("compact", on) } }
                SettingRow { label: "Page zoom"
                    Row { spacing: 4
                        IconButton { iconName: "minus"; implicitWidth: 32; implicitHeight: 32; onClicked: page.set("zoom", Math.max(0.5, Math.round((page.s.zoom - 0.1) * 10) / 10)) }
                        Text { width: 56; horizontalAlignment: Text.AlignHCenter; anchors.verticalCenter: parent.verticalCenter; text: Math.round(page.s.zoom * 100) + " %"; color: Theme.c.text; font.pixelSize: 14 }
                        IconButton { iconName: "plus"; implicitWidth: 32; implicitHeight: 32; onClicked: page.set("zoom", Math.min(2.5, Math.round((page.s.zoom + 0.1) * 10) / 10)) } } }
                SettingRow { label: "Fonts"; hint: "Pages use the NexusOS fonts"
                    Button2 { text: "Change fonts"; iconName: "external"; onClicked: Browser.openSystemSettings("kcm_fonts") } }
            }
        }
    }
    Component {
        id: privacy
        Column {
            spacing: 18
            Card {
                SettingRow { label: "Block trackers and ads"; hint: Browser.filterInfo
                    Toggle { checked: page.s.block_trackers; onToggled: on => page.set("block_trackers", on) } }
                SettingRow { label: "Use HTTPS when available"; hint: "Upgrades insecure links, and falls back if a site has no HTTPS"
                    Toggle { checked: page.s.https_upgrade; onToggled: on => page.set("https_upgrade", on) } }
                SettingRow { label: "Ask sites not to track you"; hint: "Sends Do Not Track and Global Privacy Control"
                    Toggle { checked: page.s.do_not_track; onToggled: on => page.set("do_not_track", on) } }
                SettingRow { label: "Allow third-party cookies"; hint: "Off blocks cross-site tracking cookies"
                    Toggle { checked: page.s.third_party_cookies; onToggled: on => page.set("third_party_cookies", on) } }
                SettingRow { label: "JavaScript"
                    Toggle { checked: page.s.javascript; onToggled: on => page.set("javascript", on) } }
            }
            Card {
                title: "Browsing data"
                SettingRow { label: "Clear browsing data"
                    Row { spacing: 8
                        Segmented { id: range; model: [{ value: "hour", label: "Hour" }, { value: "day", label: "Day" }, { value: "week", label: "Week" }, { value: "all", label: "All" }]; value: "hour"; onPicked: v => value = v }
                        Button2 { text: "Clear"; onClicked: { Browser.clearHistory(range.value); if (range.value === "all") Browser.clearBrowsingData(false, true, true) } } } }
                SettingRow { label: "Clear when closing"; hint: "History, cookies and cache are removed when you quit"
                    Toggle { checked: page.s.clear_on_exit; onToggled: on => page.set("clear_on_exit", on) } }
            }
        }
    }
    Component {
        id: search
        Column {
            spacing: 18
            Card {
                Repeater {
                    model: Browser.engines
                    delegate: Item {
                        required property var modelData
                        width: parent.width; height: 52
                        Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 20; height: 20; radius: 10; color: "transparent"; border.width: 2; border.color: page.s.search_engine === modelData.id ? Theme.c.accent : Theme.c.border
                            Rectangle { anchors.centerIn: parent; width: 10; height: 10; radius: 5; color: Theme.c.accent; visible: page.s.search_engine === modelData.id } }
                        Favicon { x: 34; anchors.verticalCenter: parent.verticalCenter; size: 18; title: modelData.name; url: modelData.home }
                        Text { x: 64; anchors.verticalCenter: parent.verticalCenter; text: modelData.name + (modelData.id === "duckduckgo" ? "   · private by default" : ""); color: Theme.c.text; font.pixelSize: 14 }
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.c.border; opacity: 0.6 }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: page.set("search_engine", modelData.id) }
                    }
                }
            }
        }
    }
    Component {
        id: passwords
        Column {
            spacing: 18
            property var logins: Browser.savedLogins
            Connections { target: Browser; function onPasswordsChanged() { parent.logins = Browser.savedLogins } }
            Card {
                SettingRow { label: "Offer to save passwords"; hint: Browser.passwordsAvailable ? "Kept in KDE Wallet, never in the browser's files" : "KDE Wallet is not available, so passwords can't be saved"
                    Toggle { checked: page.s.save_passwords; enabled: Browser.passwordsAvailable; onToggled: on => page.set("save_passwords", on) } }
                SettingRow { label: "Import passwords"; hint: "A CSV file exported from another browser. Delete the file afterwards."
                    Button2 { text: "Choose file"; enabled: Browser.passwordsAvailable; onClicked: csvDialog.open() } }
                SettingRow { label: "Manage in KDE Wallet"
                    Button2 { text: "Open"; iconName: "external"; onClicked: Browser.openWalletManager() } }
            }
            Card {
                title: "Saved logins · " + parent.logins.length
                Text { visible: parent.parent.logins.length === 0; topPadding: 8; bottomPadding: 14; text: "None yet"; color: Theme.c.textSecondary; font.pixelSize: 13 }
                Repeater {
                    model: parent.parent.logins
                    delegate: Item {
                        required property var modelData
                        width: parent.width; height: 48
                        Favicon { anchors.verticalCenter: parent.verticalCenter; size: 18; title: modelData.origin; url: modelData.origin }
                        Text { x: 32; width: parent.width * 0.5; anchors.verticalCenter: parent.verticalCenter; text: modelData.origin.replace(/^https?:\/\//, ""); elide: Text.ElideRight; color: Theme.c.text; font.pixelSize: 14 }
                        Text { x: parent.width * 0.55; anchors.verticalCenter: parent.verticalCenter; text: modelData.username || "(no username)"; color: Theme.c.textSecondary; font.pixelSize: 14 }
                        IconButton { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; implicitWidth: 30; implicitHeight: 30; iconSize: 15; iconName: "trash"; tip: "Delete"; onClicked: Browser.removeLogin(modelData.origin, modelData.username) }
                    }
                }
            }
        }
    }
    Component {
        id: downloads
        Card {
            SettingRow { label: "Save files to"; hint: Browser.downloadDir
                Button2 { text: "Change"; onClicked: folderDialog.open() } }
            SettingRow { label: "Open PDFs in the browser"
                Toggle { checked: page.s.pdf_viewer; onToggled: on => page.set("pdf_viewer", on) } }
            SettingRow { label: "Risky files"; hint: "Programs and disguised files are held until you choose to keep them" }
        }
    }
    Component {
        id: sites
        Column {
            spacing: 18
            property var list: Browser.sites
            Connections { target: Browser; function onSiteSettingsChanged() { parent.list = Browser.sites } }
            Text { width: parent.width; wrapMode: Text.Wrap; text: "Sites ask before using your camera, microphone, location, notifications or screen. Your answers are listed here."; color: Theme.c.textSecondary; font.pixelSize: 13 }
            Text { visible: parent.list.length === 0; text: "No site has asked yet"; color: Theme.c.textSecondary; font.pixelSize: 14 }
            Repeater {
                model: parent.list
                delegate: Card {
                    required property var modelData
                    title: modelData.host
                    Item { width: parent.width; height: 6 }
                    Flow {
                        width: parent.width; spacing: 8
                        Repeater {
                            model: Object.keys(modelData.settings).filter(k => ["camera", "microphone", "location", "notifications", "popups", "screen", "clipboard"].includes(k))
                            delegate: Tile {
                                required property string modelData
                                width: (parent.width - 16) / 3
                                iconName: ({ camera: "video", microphone: "mic", location: "location", notifications: "bell", popups: "popup", screen: "screen", clipboard: "clipboard" })[modelData]
                                label: ({ camera: "Camera", microphone: "Microphone", location: "Location", notifications: "Notifications", popups: "Pop-ups", screen: "Screen", clipboard: "Clipboard" })[modelData]
                                value: parent.parent.parent.modelData.settings[modelData]
                                onCycled: next => Browser.setSiteSetting("https://" + parent.parent.parent.modelData.host, modelData, next)
                            }
                        }
                    }
                    Item { width: parent.width; height: 40
                        Text { anchors.verticalCenter: parent.verticalCenter; text: "Forget this site"; color: Theme.c.accent; font.pixelSize: 13; font.weight: Font.DemiBold
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: Browser.forgetSite(modelData.host) } } }
                }
            }
        }
    }
    Component {
        id: languages
        Card {
            SettingRow { label: "Preferred languages"; hint: "Sent to sites, in order. Comma separated, e.g. en-US, de"
                B.TextField { width: 220; text: page.s.languages; color: Theme.c.text; background: Rectangle { radius: 8; color: Theme.c.field; border.color: Theme.c.border }
                    onEditingFinished: page.set("languages", text.split(",").map(x => x.trim()).filter(x => x).join(",")) } }
            SettingRow { label: "Check spelling"
                Toggle { checked: page.s.spellcheck; onToggled: on => page.set("spellcheck", on) } }
        }
    }
    Component {
        id: importing
        Column {
            spacing: 18
            property var sources: Browser.importSources
            Text { width: parent.width; wrapMode: Text.Wrap; text: "Bookmarks and history are copied. Passwords are imported from a CSV file in Passwords."; color: Theme.c.textSecondary; font.pixelSize: 13 }
            Card {
                Text { visible: parent.parent.sources.length === 0; topPadding: 10; bottomPadding: 14; text: "No other browser found"; color: Theme.c.textSecondary; font.pixelSize: 14 }
                Repeater {
                    model: parent.parent.sources
                    delegate: SettingRow {
                        required property var modelData
                        label: modelData.name; hint: modelData.profiles + (modelData.profiles === 1 ? " profile" : " profiles")
                        Button2 { text: "Import"; onClicked: Browser.importFrom(modelData.id) }
                    }
                }
            }
        }
    }
    Component {
        id: about
        Card {
            Item {
                width: parent.width; height: 110
                Logo { size: 64; anchors.verticalCenter: parent.verticalCenter }
                Column { x: 84; anchors.verticalCenter: parent.verticalCenter; spacing: 4
                    Text { text: "Nexus Browser"; color: Theme.c.text; font.pixelSize: 20; font.weight: Font.Bold }
                    Text { text: "Version " + Browser.version + " · Chromium " + Browser.engineVersion; color: Theme.c.textSecondary; font.pixelSize: 13 }
                    Text { text: "Part of NexusOS. Built on Qt WebEngine."; color: Theme.c.textSecondary; font.pixelSize: 13 } }
            }
        }
    }
}
