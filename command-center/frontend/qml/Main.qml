import QtQuick
import QtQuick.Window
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Nexus.Design

// Nexus Command Center shell: sidebar navigation, header (search, notifications, theme),
// a single lazy page Loader, toasts and the global command palette (Ctrl+K).
ApplicationWindow {
    id: window
    // Default size follows the screen (the dashboard is designed for ≥ 1600×950; smaller windows scroll).
    width: Standalone ? Math.min(1280, Math.max(900, Screen.desktopAvailableWidth * 0.75))
                      : Math.min(1680, Math.max(1100, Screen.desktopAvailableWidth * 0.9))
    height: Standalone ? Math.min(880, Math.max(640, Screen.desktopAvailableHeight * 0.8))
                       : Math.min(1000, Math.max(720, Screen.desktopAvailableHeight * 0.9))
    minimumWidth: Standalone ? 720 : 960
    minimumHeight: 600
    visible: true
    title: Standalone && currentMeta ? currentMeta.title : "Nexus Command Center"
    color: Theme.c.background

    // Full palette from the design tokens: Basic-style controls, dialogs and popups must not
    // inherit the desktop's (KDE/Breeze or light Fusion) palette, or text becomes unreadable.
    palette {
        window: Theme.c.background
        windowText: Theme.c.text
        base: Theme.c.surface
        alternateBase: Theme.c.surfaceElevated
        text: Theme.c.text
        placeholderText: Theme.c.textSecondary
        button: Theme.c.surfaceElevated
        buttonText: Theme.c.text
        brightText: Theme.c.textOnAccent
        highlight: Theme.c.accent
        highlightedText: Theme.c.textOnAccent
        light: Theme.c.surfaceElevated
        midlight: Theme.c.surfaceElevated
        mid: Theme.c.border
        dark: Theme.c.border
        shadow: Theme.c.background
        toolTipBase: Theme.c.surfaceElevated
        toolTipText: Theme.c.text
        link: Theme.c.accent
        linkVisited: Theme.c.accentSecondary
        disabled.text: Theme.c.textSecondary
        disabled.windowText: Theme.c.textSecondary
        disabled.buttonText: Theme.c.textSecondary
    }

    property string currentPage: InitialPage
    property string pendingIntent: InitialIntent
    property var currentMeta: App.allModules.find(m => m.id === currentPage) || App.allModules[0]
    property var currentController: null

    // Used by `nexus-center --smoke --screenshots DIR` (review and documentation captures).
    function capture(path) { shellBackdrop.grabToImage(result => result.saveToFile(path)) }

    // Height a page needs: its implicitHeight, or that of its anchored layouts plus margins.
    // Pages with their own scroll area (scrollsItself: true) always fit the viewport.
    function neededHeight(item) {
        if (!item || item.scrollsItself) return 0
        if (item.implicitHeight > 0) return item.implicitHeight
        let h = 0
        for (let i = 0; i < item.children.length; i++) {
            const c = item.children[i]
            if (!c.visible || c.implicitHeight <= 0) continue
            h = Math.max(h, c.implicitHeight + c.anchors.topMargin + c.anchors.bottomMargin)
        }
        return Math.ceil(h)
    }

    // Screenshots of the navigation (--smoke --screenshots): "hidden", "flyout" or "" (back to normal).
    function applyNavState(name) {
        sideSlot.previewHidden = name === "hidden" || name === "flyout"
        sideSlot.flyout = name === "flyout"
        if (name === "flyout") sideSlot.browse = "favourites"
        if (name === "user-menu") userMenu.openFrom(userChip)
        else userMenu.close()
    }

    // A later `nexus-center [--page X]` start (single instance): show this window, maybe on page X.
    function activateFromOutside(page, intent) {
        if (page && page !== "raise" && App.allModules.some(m => m.id === page)) {
            if (!Standalone) navigate(page, intent)
            else if (page === currentPage && intent) { pendingIntent = intent; loadPage() }
        }
        window.show(); window.raise(); window.requestActivate()
    }

    // Show a page here. Separate windows open only from the system (application menu, KRunner)
    // or on request: the "open in new window" buttons and menu entries.
    function navigate(pageId, intent) {
        if (pageId === currentPage && !intent) return
        if (Standalone && pageId !== currentPage) { App.openWindowWith("page", pageId, intent || ""); return }  // a page link in a separate window
        pendingIntent = intent || ""
        if (pageId === currentPage) loadPage()
        else currentPage = pageId
    }

    function accessText(acc) {
        return (acc.full_name || acc.user || "") + " · "
            + (acc.admin === "root" ? "root" : acc.admin === "sudo" ? (acc.auth === "not-required" ? "Administrator (sudo, no password)" : "Administrator (sudo)") : "Standard user, no admin rights")
            + (acc.reason ? "\n" + acc.reason : "")
    }

    // Open a Nexus Application: its own window when installed with a web interface, else its card.
    function openApp(appId) {
        navigate("applications", "app:" + appId)
    }
    // "Open in new window": a page, or an application's web interface (its card if it has none).
    function openInNewWindow(entry) {
        if (entry.kind === "app") App.launch("app", entry.id, "")
        else App.openWindow("page", entry.id)
    }

    onCurrentPageChanged: loadPage()
    Component.onCompleted: loadPage()

    function loadPage() {
        if (currentController) currentController.deactivate()
        const meta = App.allModules.find(m => m.id === currentPage)
        if (!meta) return
        pageLoader.startedAt = Date.now()
        currentController = App.controller(meta.id)
        pageError = currentController ? "" : App.moduleError(meta.id)
        if (!currentController) { pageLoader.source = ""; return }  // shown instead of a blank page
        pageLoader.setSource(meta.pageUrl, { controller: currentController, confirm: confirmDialog, intent: pendingIntent })
    }
    // why the current page could not be shown (its Python controller or its QML failed to load)
    property string pageError: ""

    Shortcut { sequences: ["Ctrl+K", "Ctrl+Shift+P"]; onActivated: commandPalette.openPalette() }
    Shortcut { sequence: "Ctrl+Q"; onActivated: Qt.quit() }
    Shortcut { sequence: "Ctrl+B"; enabled: !Standalone; onActivated: sideSlot.toggle() }

    Connections {
        target: App
        function onToastRequested(kind, message) { toasts.show(kind, message) }
        function onAuthRequested(request) { passwordPrompt.ask(request) }
        function onAuthPreviewClosed() { passwordPrompt.close() }
        function onNavigateRequested(page, intent) { window.navigate(page, intent) }
        function onNoticePanelRequested(shown) { shown ? noticePanel.open() : noticePanel.close() }
    }

    // Opaque backdrop so grabToImage captures (--screenshots) match what is on screen.
    Rectangle {
        id: shellBackdrop
        anchors.fill: parent
        color: Theme.c.background

        RowLayout {
            id: shell
            anchors.fill: parent
            spacing: 0

            // ------------------------------------------------------------ navigation
            // Two levels: a category rail (always shown, with pinned favourites under it) and a
            // pages panel with one-line descriptions. The panel is docked, hidden (App.navCollapsed:
            // a category click opens it over the page) or auto-hidden (opens while pointed at).
            // The show/hide toggle sits at the bottom of the rail, next to the user.
            Item {
                id: sideSlot
                visible: !Standalone
                z: 10
                Layout.fillHeight: true
                property bool previewHidden: false   // screenshots only (never stored)
                // NexusApps has no pages panel: its category opens the Nexus Applications page itself
                readonly property bool noPanel: browse === "apps"
                readonly property bool docked: !App.navAutoHide && !App.navCollapsed && !previewHidden && !noPanel
                property bool flyout: false
                readonly property bool panelShown: docked || flyout
                property string browse: window.currentMeta ? (window.currentMeta.category || "home") : "home"
                readonly property var category: App.navCategories.find(c => c.id === browse) || App.navCategories[0]
                readonly property var pages: browse === "favourites" ? App.favourites
                    : App.modules.filter(m => (m.category || "home") === browse).map(m => ({
                        kind: "page", id: m.id, title: m.title, glyph: m.glyph || "info",
                        subtitle: m.blurb || m.description || "", available: true, hint: "" }))
                Layout.preferredWidth: Theme.railWidth + (docked ? Theme.sidebarWidth : 0)

                function toggle() {
                    flyout = false
                    if (App.navAutoHide) { App.navAutoHide = false; App.navCollapsed = false }
                    else App.navCollapsed = !App.navCollapsed
                }
                function pick(catId) {
                    if (catId === "apps") { flyout = false; window.navigate("applications", "overview"); return }
                    if (!docked && flyout && browse === catId) { flyout = false; return }
                    browse = catId
                    if (!docked) { flyoutClose.stop(); flyout = true }
                }
                // Open a favourite or a page row: pages in this window, applications in their own.
                function launch(entry) {
                    if (!docked) flyout = false
                    if (entry.kind === "app") window.openApp(entry.id)
                    else if (!entry.available) {
                        App.toastRequested("info", entry.title + " is not installed yet. " + (entry.hint || ""))
                        window.navigate("applications")
                    } else window.navigate(entry.id)
                }
                onPanelShownChanged: if (!panelShown) browse = Qt.binding(() => window.currentMeta ? (window.currentMeta.category || "home") : "home")

                Timer { id: flyoutOpen; interval: 220; onTriggered: if (sideHover.hovered && !sideSlot.noPanel) sideSlot.flyout = true }
                Timer { id: flyoutClose; interval: 380; onTriggered: if (!sideHover.hovered && !navMenu.visible) sideSlot.flyout = false }
                // The floating panel lies outside this item's bounds: track rail and panel separately.
                QtObject {
                    id: sideHover
                    readonly property bool hovered: railHover.hovered || panelHover.hovered
                    onHoveredChanged: {
                        if (sideSlot.docked) return
                        if (hovered) { flyoutClose.stop(); if (App.navAutoHide) flyoutOpen.restart() }
                        else { flyoutOpen.stop(); flyoutClose.restart() }
                    }
                }

                // ---------------- category rail
                Rectangle {
                    id: rail
                    width: Theme.railWidth
                    height: parent.height
                    z: 2
                    color: Theme.dark ? Qt.darker(Theme.c.surface, 1.18) : Theme.c.surface
                    HoverHandler { id: railHover }
                    Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.c.border }
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.topMargin: Theme.s3
                        anchors.bottomMargin: Theme.s3
                        anchors.leftMargin: 8
                        anchors.rightMargin: 8
                        spacing: 4
                        Image {
                            Layout.alignment: Qt.AlignHCenter
                            Layout.bottomMargin: Theme.s2
                            source: AppIconUrl
                            sourceSize.width: 30; sourceSize.height: 30
                            HoverHandler { id: logoHover }
                            ToolTip.visible: logoHover.hovered
                            ToolTip.text: "Nexus Command Center\nNexusOS " + App.version + "\ncrafted by " + App.creator
                        }
                        Repeater {
                            model: App.navCategories
                            delegate: ItemDelegate {
                                id: catItem
                                required property var modelData
                                readonly property bool current: window.currentMeta && (window.currentMeta.category || "home") === modelData.id
                                readonly property bool browsing: sideSlot.panelShown && sideSlot.browse === modelData.id
                                Layout.fillWidth: true
                                implicitHeight: 52
                                padding: 0
                                Accessible.name: modelData.title
                                onClicked: sideSlot.pick(modelData.id)
                                onHoveredChanged: if (hovered && App.navAutoHide && sideSlot.flyout && modelData.id !== "apps") sideSlot.browse = modelData.id
                                ToolTip.visible: hovered && !sideSlot.panelShown
                                ToolTip.delay: 300
                                ToolTip.text: modelData.title + " — " + modelData.subtitle
                                contentItem: ColumnLayout {
                                    spacing: 3
                                    NxIcon {
                                        Layout.alignment: Qt.AlignHCenter
                                        name: catItem.modelData.glyph
                                        size: 20
                                        filled: catItem.modelData.id === "favourites" && (catItem.current || catItem.browsing)
                                        color: catItem.current || catItem.browsing ? Theme.c.accent : catItem.hovered ? Theme.c.text : Theme.c.textSecondary
                                    }
                                    Text {
                                        Layout.alignment: Qt.AlignHCenter
                                        text: catItem.modelData.short
                                        color: catItem.current || catItem.browsing ? Theme.c.text : Theme.c.textSecondary
                                        font.family: Theme.fontFamily; font.pixelSize: 11; font.weight: Font.DemiBold
                                    }
                                }
                                background: Rectangle {
                                    radius: 12
                                    color: catItem.browsing ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.16)
                                         : catItem.current ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.09)
                                         : catItem.hovered ? Theme.c.surfaceElevated : "transparent"
                                    Rectangle {
                                        visible: catItem.current
                                        x: -8; y: 14; width: 3; height: parent.height - 28; radius: 1.5
                                        color: Theme.c.accent
                                    }
                                }
                            }
                        }
                        // Pinned favourites: one click from anywhere, even with the panel hidden.
                        Rectangle {
                            visible: App.favourites.length > 0
                            Layout.fillWidth: true; Layout.leftMargin: 10; Layout.rightMargin: 10
                            Layout.topMargin: 4; Layout.bottomMargin: 4
                            height: 1; color: Theme.c.border
                        }
                        Flickable {
                            id: pinFlick
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            contentHeight: pinCol.implicitHeight
                            boundsBehavior: Flickable.StopAtBounds
                            Column {
                                id: pinCol
                                width: pinFlick.width
                                spacing: 4
                                Repeater {
                                    model: App.favourites
                                    delegate: ItemDelegate {
                                        id: pinItem
                                        required property var modelData
                                        readonly property bool current: modelData.kind === "page" && modelData.id === window.currentPage
                                        width: pinCol.width
                                        height: 40
                                        padding: 0
                                        Accessible.name: modelData.title
                                        onClicked: sideSlot.launch(modelData)
                                        ToolTip.visible: hovered
                                        ToolTip.delay: 150
                                        ToolTip.text: modelData.title + (modelData.available ? "" : " (not installed)")
                                        TapHandler {
                                            acceptedButtons: Qt.RightButton
                                            onTapped: navMenu.show(pinItem.modelData)
                                        }
                                        contentItem: Item {
                                            NxIcon {
                                                anchors.centerIn: parent
                                                name: pinItem.modelData.glyph
                                                size: 18
                                                opacity: pinItem.modelData.available ? 1 : 0.45
                                                color: pinItem.current ? Theme.c.accent : pinItem.hovered ? Theme.c.text : Theme.c.textSecondary
                                            }
                                            Rectangle {
                                                visible: pinItem.modelData.kind === "app"
                                                anchors.right: parent.right; anchors.bottom: parent.bottom
                                                anchors.rightMargin: 9; anchors.bottomMargin: 7
                                                width: 7; height: 7; radius: 3.5
                                                color: pinItem.modelData.available ? Theme.c.positive : Theme.c.border
                                                border.color: rail.color; border.width: 1
                                            }
                                        }
                                        background: Rectangle {
                                            radius: 10
                                            color: pinItem.current ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.12)
                                                 : pinItem.hovered ? Theme.c.surfaceElevated : "transparent"
                                        }
                                    }
                                }
                            }
                        }
                        // Panel hidden: a quiet "show" button and the user's initial at the bottom of the rail.
                        NxIconButton {
                            visible: !sideSlot.panelShown && !(sideSlot.noPanel && !App.navAutoHide && !App.navCollapsed)
                            Layout.alignment: Qt.AlignHCenter
                            iconName: "sidebar"; iconSize: 17; implicitWidth: 36; implicitHeight: 32
                            tip: "Show the pages panel (Ctrl+B)"
                            onClicked: sideSlot.toggle()
                        }
                        Rectangle {
                            id: railUser
                            visible: !sideSlot.panelShown
                            readonly property var acc: App.access || ({})
                            Layout.alignment: Qt.AlignHCenter
                            width: 34; height: 34; radius: 17
                            color: acc.admin === "none" ? Theme.c.border : Theme.c.accent
                            Accessible.name: "Signed in as " + (acc.user || "")
                            Text { anchors.centerIn: parent; text: (railUser.acc.user || "?").charAt(0).toUpperCase(); color: Theme.c.textOnAccent; font.family: Theme.fontFamily; font.weight: Font.Bold }
                            HoverHandler { id: railUserHover; cursorShape: Qt.PointingHandCursor }
                            TapHandler { onTapped: userMenu.openFrom(railUser) }
                            ToolTip.visible: railUserHover.hovered && !userMenu.visible
                            ToolTip.text: window.accessText(acc)
                        }
                    }
                }

                // shadow while the panel floats over the page
                Rectangle {
                    visible: !sideSlot.docked && sidePanel.width > 4
                    x: rail.width + sidePanel.width; width: 22; height: parent.height
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: Qt.rgba(0, 0, 0, Theme.dark ? 0.35 : 0.12) }
                        GradientStop { position: 1; color: "transparent" }
                    }
                }

                // ---------------- pages panel
                Rectangle {
                    id: sidePanel
                    x: rail.width
                    height: parent.height
                    width: sideSlot.panelShown ? Theme.sidebarWidth : 0
                    Behavior on width { enabled: !sideSlot.docked; NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
                    visible: width > 0
                    color: Theme.c.surface
                    clip: true
                    HoverHandler { id: panelHover }
                    Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.c.border }
                    ColumnLayout {
                        width: Theme.sidebarWidth - 1
                        height: parent.height
                        spacing: 0
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.margins: Theme.s4
                            Layout.bottomMargin: Theme.s3
                            spacing: 2
                            Text { text: sideSlot.category.title; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle + 1; font.weight: Font.Bold; Layout.fillWidth: true; elide: Text.ElideRight }
                            Text { text: sideSlot.category.subtitle; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall + 1; Layout.fillWidth: true; elide: Text.ElideRight }
                        }
                        Rectangle { Layout.fillWidth: true; Layout.leftMargin: Theme.s3; Layout.rightMargin: Theme.s3; height: 1; color: Theme.c.border }
                        ListView {
                            id: nav
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.topMargin: Theme.s2
                            leftMargin: Theme.s2; rightMargin: Theme.s2
                            model: sideSlot.pages
                            spacing: 2
                            clip: true
                            keyNavigationEnabled: true
                            delegate: ItemDelegate {
                                id: navItem
                                required property var modelData
                                readonly property bool pinned: modelData.kind === "app" || sideSlot.browse === "favourites"
                                    ? true : App.favourites.some(f => f.kind === "page" && f.id === modelData.id)
                                width: nav.width - nav.leftMargin - nav.rightMargin
                                height: 58
                                padding: 0
                                highlighted: modelData.kind === "page" && modelData.id === window.currentPage
                                Accessible.name: modelData.title
                                onClicked: sideSlot.launch(modelData)
                                TapHandler {
                                    acceptedButtons: Qt.RightButton
                                    onTapped: navMenu.show(navItem.modelData)
                                }
                                contentItem: RowLayout {
                                    spacing: Theme.s3
                                    Rectangle {
                                        Layout.leftMargin: 10
                                        width: 34; height: 34; radius: 10
                                        color: navItem.highlighted ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.16) : Theme.c.surfaceElevated
                                        opacity: navItem.modelData.available ? 1 : 0.55
                                        NxIcon {
                                            anchors.centerIn: parent
                                            name: navItem.modelData.glyph
                                            size: 17
                                            color: navItem.highlighted ? Theme.c.accent : navItem.hovered ? Theme.c.text : Theme.c.textSecondary
                                        }
                                    }
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 1
                                        Text {
                                            text: navItem.modelData.title
                                            color: navItem.highlighted || navItem.hovered ? Theme.c.text : Qt.lighter(Theme.c.textSecondary, Theme.dark ? 1.15 : 0.85)
                                            font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.DemiBold
                                            elide: Text.ElideRight; Layout.fillWidth: true
                                        }
                                        Text {
                                            text: navItem.modelData.available ? navItem.modelData.subtitle : "Not installed"
                                            color: navItem.modelData.available ? Theme.c.textSecondary : Theme.c.warning
                                            font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                                            elide: Text.ElideRight; Layout.fillWidth: true
                                        }
                                    }
                                    NxIconButton {
                                        visible: navItem.hovered && navItem.modelData.available !== false
                                        iconName: "popout"; iconSize: 14; implicitWidth: 28; implicitHeight: 28
                                        tip: "Open in new window"
                                        onClicked: { if (!sideSlot.docked) sideSlot.flyout = false; window.openInNewWindow(navItem.modelData) }
                                    }
                                    // Pin / unpin (always visible once pinned).
                                    NxIconButton {
                                        Layout.rightMargin: 4
                                        visible: navItem.hovered || pinnedHere
                                        readonly property bool pinnedHere: sideSlot.browse !== "favourites" && navItem.pinned
                                        iconName: "star"; iconSize: 15; implicitWidth: 28; implicitHeight: 28
                                        active: navItem.pinned
                                        tip: navItem.pinned ? "Remove from Favourites" : "Pin to Favourites"
                                        onClicked: App.setFavourite(navItem.modelData.kind, navItem.modelData.id, !navItem.pinned)
                                    }
                                }
                                background: Rectangle {
                                    radius: 10
                                    gradient: navItem.highlighted ? activeGrad : null
                                    color: navItem.hovered ? Theme.c.surfaceElevated : "transparent"
                                    Gradient {
                                        id: activeGrad
                                        orientation: Gradient.Horizontal
                                        GradientStop { position: 0; color: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.15) }
                                        GradientStop { position: 1; color: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.03) }
                                    }
                                }
                            }
                            // Empty favourites
                            ColumnLayout {
                                visible: nav.count === 0
                                anchors.centerIn: parent
                                width: parent.width - 2 * Theme.s5
                                spacing: Theme.s2
                                NxIcon { Layout.alignment: Qt.AlignHCenter; name: "star"; size: 26 }
                                Text {
                                    Layout.fillWidth: true
                                    horizontalAlignment: Text.AlignHCenter
                                    text: sideSlot.browse === "favourites" ? "Nothing pinned yet" : "No pages here yet"
                                    color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold
                                }
                                Text {
                                    Layout.fillWidth: true
                                    horizontalAlignment: Text.AlignHCenter
                                    wrapMode: Text.Wrap
                                    text: sideSlot.browse === "favourites"
                                        ? "Use the star next to any page, or Pin to Favourites on a Nexus Application card. Pinned items also appear in the rail."
                                        : "Tools in this group appear once they are installed."
                                    color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall + 1
                                }
                            }
                        }
                        // Who is signed in and what they may do; the button hides the panel.
                        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.c.border }
                        RowLayout {
                            id: userChip
                            objectName: "userChip"
                            readonly property var acc: App.access || ({})
                            Layout.fillWidth: true
                            Layout.margins: Theme.s3
                            spacing: Theme.s2
                            Accessible.name: "Signed in as " + (acc.user || "")
                            Rectangle {
                                width: 34; height: 34; radius: 17
                                color: userChip.acc.admin === "none" ? Theme.c.border : Theme.c.accent
                                Text { anchors.centerIn: parent; text: (userChip.acc.user || "?").charAt(0).toUpperCase(); color: Theme.c.textOnAccent; font.family: Theme.fontFamily; font.weight: Font.Bold }
                            }
                            ColumnLayout {
                                spacing: 0
                                Layout.fillWidth: true
                                Text { text: userChip.acc.full_name || userChip.acc.user || ""; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.DemiBold; elide: Text.ElideRight; Layout.fillWidth: true }
                                Text {
                                    text: userChip.acc.admin === "root" ? "root" : userChip.acc.admin === "sudo" ? "Administrator" : "Standard user"
                                    color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; elide: Text.ElideRight; Layout.fillWidth: true
                                }
                                HoverHandler { id: chipHover; cursorShape: Qt.PointingHandCursor }
                                ToolTip.visible: chipHover.hovered && !userMenu.visible
                                ToolTip.text: window.accessText(userChip.acc)
                            }
                            TapHandler { onTapped: userMenu.openFrom(userChip) }
                            NxIconButton {
                                visible: sideSlot.docked
                                iconName: "sidebar"; iconSize: 17; implicitWidth: 32; implicitHeight: 32
                                tip: "Hide the pages panel (Ctrl+B)"
                                onClicked: sideSlot.toggle()
                            }
                        }
                    }
                }
                // The user menu: profile, administration, session and power (Plasma confirms log out,
                // restart and shut down with its own dialog).
                Menu {
                    id: userMenu
                    objectName: "userMenu"
                    readonly property var acc: App.access || ({})
                    function openFrom(item) { popup(item, 0, -implicitHeight - 6) }
                    onClosed: if (!sideSlot.docked && !sideHover.hovered) flyoutClose.restart()
                    MenuItem {
                        enabled: false
                        text: (userMenu.acc.full_name || userMenu.acc.user || "") + "  ·  " + (userMenu.acc.admin === "none" ? "Standard user" : "Administrator")
                    }
                    MenuSeparator {}
                    MenuItem { objectName: "menuProfile"; text: "Edit profile"; onTriggered: window.navigate("profile") }
                    MenuItem { text: "Change password…"; onTriggered: window.navigate("profile", "password") }
                    MenuItem {
                        visible: App.canAdmin; height: visible ? implicitHeight : 0
                        text: "Users && Sign-in"; onTriggered: window.navigate("users")
                    }
                    MenuItem { text: "Settings"; onTriggered: window.navigate("settings") }
                    MenuSeparator {}
                    MenuItem { text: "Lock screen"; onTriggered: App.sessionAction("lock") }
                    MenuItem { text: "Switch user"; onTriggered: App.sessionAction("switch-user") }
                    MenuItem { text: "Sleep"; onTriggered: App.sessionAction("suspend") }
                    MenuSeparator {}
                    MenuItem { text: "Log out…"; onTriggered: App.sessionAction("logout") }
                    MenuItem { text: "Restart…"; onTriggered: App.sessionAction("restart") }
                    MenuItem { text: "Shut down…"; onTriggered: App.sessionAction("shutdown") }
                }
                Menu {
                    id: navMenu
                    property var entry: ({})
                    property bool listed: false
                    property bool pinned: false
                    function show(e) {
                        entry = e
                        pinned = App.isFavourite(e.kind, e.id)
                        listed = e.kind === "page" ? App.inMenu("page", e.id) : false
                        popup()
                    }
                    onClosed: if (!sideSlot.docked && !sideHover.hovered) flyoutClose.restart()
                    MenuItem { text: "Open"; onTriggered: sideSlot.launch(navMenu.entry) }
                    MenuItem { text: "Open in new window"; onTriggered: window.openInNewWindow(navMenu.entry) }
                    MenuSeparator {}
                    MenuItem { text: navMenu.pinned ? "Remove from Favourites" : "Pin to Favourites"; onTriggered: App.setFavourite(navMenu.entry.kind, navMenu.entry.id, !navMenu.pinned) }
                    MenuItem {
                        visible: navMenu.entry.kind === "page"
                        height: visible ? implicitHeight : 0
                        text: navMenu.listed ? "Remove from application menu" : "Add to application menu"
                        onTriggered: App.setInMenu("page", navMenu.entry.id, !navMenu.listed)
                    }
                }
            }

            // ------------------------------------------------------------ main area
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 0
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 52
                    color: Theme.c.background
                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.c.border }
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: Theme.s5
                        anchors.rightMargin: Theme.s4
                        spacing: Theme.s2
                        NxIcon { visible: Standalone; name: window.currentMeta ? (window.currentMeta.glyph || "info") : "info"; size: 18; color: Theme.c.accent }
                        Text {
                            text: Standalone ? (window.currentMeta ? window.currentMeta.title : "") : "NexusOS  ›  " + (window.currentMeta ? window.currentMeta.title : "")
                            color: Standalone ? Theme.c.text : Theme.c.textSecondary
                            font.pixelSize: Standalone ? Theme.fontTitle - 1 : Theme.fontBody; font.weight: Standalone ? Font.DemiBold : Font.Normal
                            font.family: Theme.fontFamily; Layout.fillWidth: true; elide: Text.ElideRight
                        }
                        // Search box look-alike: opens the command palette.
                        Rectangle {
                            id: searchBox
                            visible: !Standalone
                            Layout.preferredWidth: Math.min(300, Math.max(180, window.width * 0.2))
                            Layout.preferredHeight: Theme.controlHeight
                            radius: Theme.radiusSmall
                            color: searchHover.hovered ? Theme.c.surfaceElevated : Theme.c.surface
                            border.color: Theme.c.border
                            Accessible.role: Accessible.Button
                            Accessible.name: "Search (Ctrl+K)"
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: Theme.s2; anchors.rightMargin: Theme.s2
                                spacing: Theme.s2
                                NxIcon { name: "search"; size: 15 }
                                Text { text: "Search…"; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; Layout.fillWidth: true; elide: Text.ElideRight }
                                Rectangle {
                                    implicitWidth: kbd.implicitWidth + 10; implicitHeight: 20; radius: 4
                                    color: Theme.c.background; border.color: Theme.c.border
                                    Text { id: kbd; anchors.centerIn: parent; text: "Ctrl K"; color: Theme.c.textSecondary; font.family: Theme.monoFamily; font.pixelSize: Theme.fontSmall }
                                }
                            }
                            HoverHandler { id: searchHover; cursorShape: Qt.PointingHandCursor }
                            TapHandler { onTapped: commandPalette.openPalette() }
                        }
                        NxIconButton {
                            visible: !Standalone
                            iconName: "popout"
                            tip: "Open " + (window.currentMeta ? window.currentMeta.title : "this page") + " in its own window (stays open without the Command Center)"
                            onClicked: App.openWindow("page", window.currentPage)
                        }
                        NxButton {
                            visible: Standalone
                            variant: "ghost"
                            iconName: Win.inMenu ? "check" : "plus"
                            text: Win.inMenu ? "In application menu" : "Add to application menu"
                            onClicked: Win.setInMenu(!Win.inMenu)
                        }
                        NxButton {
                            visible: Standalone
                            variant: "ghost"
                            iconName: "external"
                            text: "Command Center"
                            onClicked: Win.openCommandCenter()
                        }
                        NxIconButton {
                            id: bell
                            visible: !Standalone
                            iconName: "bell"
                            tip: App.unread > 0 ? App.unread + " unread notifications" : "Notifications"
                            badge: App.unread
                            active: noticePanel.visible
                            onClicked: noticePanel.visible ? noticePanel.close() : noticePanel.open()
                        }
                        NxIconButton {
                            iconName: Theme.dark ? "sun" : "moon"
                            tip: Theme.dark ? "Switch to the light theme" : "Switch to the dark theme"
                            onClicked: App.dark = !App.dark
                        }
                    }
                }
                // Pages scroll as a whole when the window is smaller than their content.
                Flickable {
                    id: pageFlick
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    contentWidth: width
                    contentHeight: Math.max(height, window.neededHeight(pageLoader.item))
                    boundsBehavior: Flickable.StopAtBounds
                    interactive: contentHeight > height + 1
                    ScrollBar.vertical: ScrollBar { policy: pageFlick.interactive ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
                Loader {
                    id: pageLoader
                    property double startedAt: 0
                    width: pageFlick.width
                    height: pageFlick.contentHeight
                    asynchronous: false
                    onStatusChanged: if (status === Loader.Error) window.pageError = "This page could not be displayed: its QML failed to load. Run nexus-center from a terminal to see the error."
                    onLoaded: {
                        pageFlick.contentY = 0
                        App.recordPageLoad(window.currentPage, Date.now() - startedAt)
                        if (window.currentController) window.currentController.activate()
                    }
                }
                NxErrorState {
                    objectName: "pageError"
                    x: Theme.s5; y: Theme.s5
                    width: pageFlick.width - 2 * Theme.s5
                    message: window.pageError
                    onRetry: window.loadPage()
                }
                }
            }
        }
    }

    NxConfirmDialog { id: confirmDialog; parent: Overlay.overlay }
    NxPasswordPrompt {
        id: passwordPrompt
        parent: shellBackdrop
        onSubmitted: password => App.submitPassword(password)
        onCancelled: App.cancelAuth()
    }

    // ------------------------------------------------------------ notification panel (bell)
    // A plain item (not a Popup) so --screenshots captures it like the rest of the shell.
    Item {
        id: noticePanel
        parent: shellBackdrop
        anchors.fill: parent
        visible: false
        z: 50
        function open() { App.refreshUnread(); visible = true }
        function close() { visible = false }
        MouseArea { anchors.fill: parent; onClicked: noticePanel.close() }   // click outside closes
        Shortcut { sequence: "Escape"; enabled: noticePanel.visible; onActivated: noticePanel.close() }
    Rectangle {
        x: parent.width - width - Theme.s4
        y: 50
        width: Math.min(400, parent.width - 40)
        height: Math.min(520, parent.height - 80)
        color: Theme.c.surfaceElevated
        radius: Theme.radius
        border.color: Theme.c.border
        MouseArea { anchors.fill: parent }   // keep clicks inside the panel
        ColumnLayout {
            anchors.fill: parent
            spacing: 0
            RowLayout {
                Layout.fillWidth: true
                Layout.margins: Theme.s3
                Text { text: "Notifications"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle; font.weight: Font.DemiBold; Layout.fillWidth: true }
                NxButton { text: "Clear all"; variant: "ghost"; visible: App.notices.length > 0; onClicked: App.dismissNotice(-1) }
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.c.border }
            ListView {
                id: noticeList
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: App.notices
                ScrollBar.vertical: ScrollBar {}
                delegate: Item {
                    required property var modelData
                    width: noticeList.width
                    height: noticeRow.implicitHeight + Theme.s3 * 2
                    Rectangle { anchors.fill: parent; color: noticeHover.hovered ? Theme.c.surface : "transparent" }
                    HoverHandler { id: noticeHover }
                    RowLayout {
                        id: noticeRow
                        anchors.fill: parent; anchors.margins: Theme.s3
                        spacing: Theme.s2
                        Rectangle { Layout.alignment: Qt.AlignTop; Layout.topMargin: 5; width: 8; height: 8; radius: 4; color: Theme.statusColor(modelData.severity === "success" ? "ok" : modelData.severity) }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            Text { text: modelData.title + (modelData.count > 1 ? "  ×" + modelData.count : ""); color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.DemiBold; wrapMode: Text.Wrap; Layout.fillWidth: true }
                            Text { text: modelData.body; visible: text.length > 0; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall + 1; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight; Layout.fillWidth: true }
                            Text { text: new Date(modelData.ts * 1000).toLocaleString(Qt.locale(), Locale.ShortFormat) + "  ·  " + modelData.category; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                        }
                        NxIconButton { Layout.alignment: Qt.AlignTop; iconName: "cross"; iconSize: 15; implicitWidth: 26; implicitHeight: 26; tip: "Dismiss"; onClicked: App.dismissNotice(modelData.id) }
                    }
                }
                ColumnLayout {
                    anchors.centerIn: parent
                    visible: noticeList.count === 0
                    spacing: Theme.s2
                    NxIcon { Layout.alignment: Qt.AlignHCenter; name: "bell"; size: 28 }
                    Text { Layout.alignment: Qt.AlignHCenter; text: "You're all caught up"; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold }
                    Text { Layout.alignment: Qt.AlignHCenter; text: "Updates, failures, certificate and disk alerts appear here."; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                }
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.c.border }
            RowLayout {
                Layout.fillWidth: true
                Layout.margins: Theme.s2
                NxButton { text: "History and settings"; variant: "ghost"; iconName: "external"; onClicked: { noticePanel.close(); window.navigate("notifications") } }
                Item { Layout.fillWidth: true }
            }
        }
    }
    }

    // ------------------------------------------------------------ toasts
    Column {
        id: toasts
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: Theme.s4
        spacing: Theme.s2
        z: 100
        function show(kind, message) { toastModel.append({ kind: kind, message: message }); if (toastModel.count > 4) toastModel.remove(0) }
        Repeater {
            model: ListModel { id: toastModel }
            delegate: Rectangle {
                required property string kind
                required property string message
                required property int index
                width: 380
                height: msg.implicitHeight + Theme.s3 * 2
                radius: Theme.radiusSmall
                color: Theme.c.surfaceElevated
                border.color: Theme.statusColor(kind)
                Text { id: msg; anchors.fill: parent; anchors.margins: Theme.s3; text: message; wrapMode: Text.WordWrap; color: Theme.c.text; font.pixelSize: Theme.fontBody; font.family: Theme.fontFamily }
                Timer { running: true; interval: 6000; onTriggered: if (index < toastModel.count) toastModel.remove(index) }
                TapHandler { onTapped: toastModel.remove(index) }
            }
        }
    }

    // ------------------------------------------------------------ command palette
    Popup {
        id: commandPalette
        modal: true
        x: (window.width - width) / 2
        y: 80
        width: Math.min(720, window.width - 80)
        height: 460
        padding: Theme.s3
        background: Rectangle { color: Theme.c.surfaceElevated; radius: Theme.radius; border.color: Theme.c.border }
        function openPalette() { query.text = ""; App.search(""); open(); query.forceActiveFocus() }
        function choose(r) {
            if (!r) return
            close()
            if (r.kind === "page") window.navigate(r.target)
            else if (r.kind === "setting") { if (r.target.startsWith("native:")) window.navigate("settings", r.target); else App.openSetting(r.target) }
            else if (r.kind === "package") window.navigate("packages", "details:" + r.target)
            else if (r.kind === "ssh") window.navigate("terminal", "profile:" + r.target)
            else if (r.kind === "app") window.openApp(r.target)
            else if (r.kind === "route") window.navigate("gateway", "route:" + r.target)
            else if (r.kind === "file") window.navigate("files", "file:" + r.target)
            else if (r.kind === "action") {
                if (r.requiresConfirmation || r.requires_confirmation)
                    confirmDialog.ask(r.title, "This is an administrative action. Run it now?", [r.target], "Run", true, () => App.runAction(r.target))
                else App.runAction(r.target)
            }
        }
        ColumnLayout {
            anchors.fill: parent
            spacing: Theme.s2
            NxTextField {
                id: query
                Layout.fillWidth: true
                placeholderText: "Search settings, software, SSH hosts, containers, apps, files and actions"
                onTextChanged: { App.search(text); results.currentIndex = 0 }
                Keys.onDownPressed: results.incrementCurrentIndex()
                Keys.onUpPressed: results.decrementCurrentIndex()
                Keys.onReturnPressed: commandPalette.choose(App.searchResults[results.currentIndex])
                Keys.onEscapePressed: commandPalette.close()
            }
            ListView {
                id: results
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: App.searchResults
                delegate: ItemDelegate {
                    required property var modelData
                    required property int index
                    width: results.width
                    highlighted: index === results.currentIndex
                    onClicked: commandPalette.choose(modelData)
                    contentItem: RowLayout {
                        Text { text: parent.parent.modelData.kind; color: Theme.c.accent; font.pixelSize: Theme.fontSmall; font.family: Theme.monoFamily; Layout.preferredWidth: 70 }
                        Text { text: parent.parent.modelData.title; color: Theme.c.text; font.pixelSize: Theme.fontBody; font.family: Theme.fontFamily; Layout.preferredWidth: 240; elide: Text.ElideRight }
                        Text { text: parent.parent.modelData.subtitle; color: Theme.c.textSecondary; font.pixelSize: Theme.fontSmall; font.family: Theme.fontFamily; Layout.fillWidth: true; elide: Text.ElideRight }
                    }
                    background: Rectangle { radius: Theme.radiusSmall; color: parent.highlighted ? Theme.c.backgroundSecondary : "transparent" }
                }
                Text { anchors.centerIn: parent; visible: results.count === 0; text: query.text.length < 2 ? "Type at least two characters" : "No results"; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
            }
            Text { text: "Actions never run on match: administrative ones ask for confirmation."; color: Theme.c.textSecondary; font.pixelSize: Theme.fontSmall; font.family: Theme.fontFamily }
        }
    }
}
