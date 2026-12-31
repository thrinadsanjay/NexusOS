import QtQuick
import QtQuick.Controls.Basic as B
import QtWebEngine
import NexusBrowser

// One tab: an internal page (nexus://…) or a WebEngineView created on first web navigation.
Item {
    id: tab
    property string uid: ""
    property WebEngineProfile profile
    property bool isPrivate: false
    property var win
    property string address: "nexus://newtab"
    readonly property bool internal: address.startsWith("nexus://")
    readonly property string internalPage: internal ? address.substring(8).split("/")[0] : ""
    property bool everWeb: false
    readonly property var view: loader.item
    property string title: internal ? ({ newtab: isPrivate ? "Private tab" : "New tab", settings: "Settings", history: "History", bookmarks: "Bookmarks", downloads: "Downloads" })[internalPage] || "Nexus" : (view && view.title ? view.title : address)
    property url icon: !internal && view ? view.icon : ""
    readonly property bool loading: !internal && !!view && view.loading
    readonly property int progress: view ? view.loadProgress : 0
    readonly property bool canGoBack: !internal ? (!!view && view.canGoBack) : (!!view && everWeb)
    readonly property bool canGoForward: !internal && !!view && view.canGoForward
    readonly property bool secure: address.startsWith("https://")
    readonly property bool audible: !!view && view.recentlyAudible
    readonly property bool muted: !!view && view.audioMuted
    property int blocked: 0
    property var certError: null
    property string blockedPopup: ""
    property string failedUrl: ""
    property string failure: ""
    property real zoom: 1.0
    signal openRequested(var request, bool background)
    signal permissionAsked(var permission, string key)
    signal loginOffered()
    signal fullScreen(bool on)
    signal visited()
    signal passkeyRequested(var request, string site)

    function navigate(url) {
        if (!url) return
        failure = ""
        if (url.startsWith("nexus://")) { address = url; return }
        address = url
        everWeb = true
        if (view) view.url = url
    }
    function goBack() { if (internal && view && everWeb) address = view.url.toString(); else if (view) view.goBack() }
    function goForward() { if (view) view.goForward() }
    function reload(bypass) { if (internal) return; failure = ""; if (!view) return; bypass ? view.reloadAndBypassCache() : view.reload() }
    function stop() { if (view) view.stop() }
    function applyZoom() {
        const site = Browser.siteSettings(address).zoom
        zoom = site > 0 ? site : Browser.settings.zoom
        if (view) view.zoomFactor = zoom
    }
    function setZoom(z) {
        zoom = Math.max(0.3, Math.min(3.0, Math.round(z * 100) / 100))
        if (view) view.zoomFactor = zoom
        Browser.setSiteSetting(address, "zoom", Math.abs(zoom - Browser.settings.zoom) < 0.001 ? "0" : String(zoom))
    }
    function explain(err) {
        const known = { ERR_NAME_NOT_RESOLVED: "The address could not be found", ERR_CONNECTION_REFUSED: "The site refused to connect",
                        ERR_INTERNET_DISCONNECTED: "You are offline", ERR_CONNECTION_TIMED_OUT: "The site took too long to respond",
                        ERR_TIMED_OUT: "The site took too long to respond", ERR_ADDRESS_UNREACHABLE: "The address can't be reached",
                        ERR_CONNECTION_RESET: "The connection was reset", ERR_UNSAFE_PORT: "This port is blocked for safety",
                        ERR_SSL_PROTOCOL_ERROR: "The site sent an invalid secure response", ERR_BLOCKED_BY_CLIENT: "Blocked as a tracker" }
        const code = (err || "").replace(/^net::/, "")
        return known[code] || (code ? code.replace(/^ERR_/, "").replace(/_/g, " ").toLowerCase().replace(/^./, c => c.toUpperCase()) : "The page could not be loaded")
    }
    function runScript(js) { if (view) view.runJavaScript(js) }
    function refreshBlocked() { blocked = internal ? 0 : Browser.blockedFor(address) }

    Connections { target: Browser; function onBlockedChanged() { tab.refreshBlocked() } }

    Loader {
        id: loader
        anchors.fill: parent
        active: tab.everWeb
        visible: !tab.internal && !tab.certError && !tab.failure
        sourceComponent: WebEngineView {
            id: web
            profile: tab.profile
            zoomFactor: tab.zoom
            backgroundColor: "white"  // what pages without a background expect
            settings.forceDarkMode: Browser.settings.dark_pages
            settings.javascriptEnabled: Browser.settings.javascript
            settings.pdfViewerEnabled: Browser.settings.pdf_viewer
            settings.pluginsEnabled: true
            settings.fullScreenSupportEnabled: true
            settings.javascriptCanOpenWindows: true
            settings.screenCaptureEnabled: true
            settings.focusOnNavigationEnabled: true
            settings.dnsPrefetchEnabled: false
            settings.hyperlinkAuditingEnabled: false
            settings.errorPageEnabled: false
            onUrlChanged: {
                const u = url.toString()
                if (u && !u.startsWith("about:")) tab.address = u
                tab.applyZoom()
            }
            onLoadingChanged: info => {
                const u = info.url.toString()
                if (info.status === WebEngineView.LoadStartedStatus) {
                    tab.failure = ""
                    Browser.resetBlocked(u)
                    tab.blockedPopup = ""
                } else if (info.status === WebEngineView.LoadSucceededStatus) {
                    if (!tab.isPrivate) Browser.addVisit(u, title)
                    tab.visited()
                } else if (info.status === WebEngineView.LoadFailedStatus && info.errorDomain !== WebEngineView.NoErrorDomain
                           && info.errorCode !== -3 /* aborted */) {
                    if (u.startsWith("https://") && info.errorDomain === WebEngineView.InternalErrorDomain && Browser.settings.https_upgrade) {
                        Browser.httpsFailed(u)  // the site has no HTTPS: load it as typed, once
                    }
                    tab.failedUrl = u
                    tab.address = u
                    tab.failure = tab.explain(info.errorString)
                }
                tab.refreshBlocked()
            }
            onTitleChanged: if (!tab.isPrivate && title) Browser.setTitle(url.toString(), title)
            onNewWindowRequested: request => {
                if (!request.userInitiated && Browser.permission(tab.address, "popups") !== "allow") {
                    tab.blockedPopup = request.requestedUrl.toString()
                    return
                }
                tab.openRequested(request, request.destination === WebEngineNewWindowRequest.InNewBackgroundTab)
            }
            onPermissionRequested: permission => {
                const t = permission.permissionType
                const key = t === WebEnginePermission.PermissionType.Geolocation ? "location"
                          : t === WebEnginePermission.PermissionType.MediaAudioCapture ? "microphone"
                          : t === WebEnginePermission.PermissionType.MediaVideoCapture ? "camera"
                          : t === WebEnginePermission.PermissionType.MediaAudioVideoCapture ? "camera+microphone"
                          : t === WebEnginePermission.PermissionType.Notifications ? "notifications"
                          : (t === WebEnginePermission.PermissionType.DesktopVideoCapture || t === WebEnginePermission.PermissionType.DesktopAudioVideoCapture) ? "screen"
                          : t === WebEnginePermission.PermissionType.ClipboardReadWrite ? "clipboard" : ""
                if (!key) { permission.deny(); return }
                const values = key.split("+").map(k => Browser.permission(permission.origin.toString(), k))
                if (values.every(v => v === "allow")) permission.grant()
                else if (values.some(v => v === "block")) permission.deny()
                else tab.permissionAsked(permission, key)
            }
            onCertificateError: error => { error.defer(); tab.certError = error }
            onWebAuthUxRequested: request => tab.passkeyRequested(request, Browser.hostOf(tab.address))
            onFullScreenRequested: request => { request.accept(); tab.fullScreen(request.toggleOn) }
            onJavaScriptConsoleMessage: (level, message, line, source) => {
                if (message.startsWith("nexus-login:") && Browser.loginSubmitted(tab.address, message)) tab.loginOffered()
            }
            onRenderProcessTerminated: (status, code) => {
                if (status !== WebEngineView.NormalTerminationStatus) { tab.failedUrl = tab.address; tab.failure = "This page stopped working" }
            }
            onFindTextFinished: result => { if (tab.win) tab.win.findResult(result.numberOfMatches, result.activeMatch) }
            Component.onCompleted: { url = tab.address; tab.applyZoom() }
        }
    }

    // ---- internal pages ----
    Loader {
        anchors.fill: parent
        active: tab.internal
        source: !tab.internal ? "" : tab.internalPage === "newtab" ? (tab.isPrivate ? "pages/PrivatePage.qml" : "pages/NewTabPage.qml")
              : tab.internalPage === "settings" ? "pages/SettingsPage.qml"
              : tab.internalPage === "history" ? "pages/HistoryPage.qml"
              : tab.internalPage === "bookmarks" ? "pages/BookmarksPage.qml"
              : tab.internalPage === "downloads" ? "pages/DownloadsPage.qml" : "pages/NewTabPage.qml"
        onLoaded: { item.tab = tab; if (item.section !== undefined) item.section = Qt.binding(() => tab.address.substring(8).split("/")[1] || "") }
    }

    // ---- page could not load ----
    Rectangle {
        anchors.fill: parent
        visible: tab.failure !== "" && !tab.internal && !tab.certError
        color: Theme.c.background
        Column {
            anchors.centerIn: parent; width: Math.min(520, parent.width - 60); spacing: 14
            Icon { name: "globe"; size: 46; color: Theme.c.textSecondary; anchors.horizontalCenter: parent.horizontalCenter }
            Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: "Can't reach this page"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: 22; font.weight: Font.Bold }
            Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; text: Browser.hostOf(tab.failedUrl) + " · " + tab.failure; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: 14 }
            Button2 { text: "Try again"; iconName: "reload"; primary: true; anchors.horizontalCenter: parent.horizontalCenter; onClicked: { tab.failure = ""; if (tab.view) tab.view.url = tab.failedUrl } }
        }
    }

    // ---- certificate interstitial ----
    Rectangle {
        anchors.fill: parent
        visible: !!tab.certError
        color: Theme.c.background
        Column {
            anchors.centerIn: parent; width: Math.min(560, parent.width - 60); spacing: 14
            Icon { name: "warning"; size: 50; color: Theme.c.negative; anchors.horizontalCenter: parent.horizontalCenter }
            Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: "This connection is not private"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: 22; font.weight: Font.Bold }
            Text {
                width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                text: tab.certError ? (Browser.hostOf(tab.certError.url.toString()) + " has a certificate that can't be trusted: " + tab.certError.description) : ""
                color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: 14
            }
            Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; text: "Someone could be trying to read what you send to this site, such as passwords."; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: 13 }
            Row {
                anchors.horizontalCenter: parent.horizontalCenter; spacing: 10
                Button2 { text: "Back to safety"; primary: true; onClicked: { const e = tab.certError; tab.certError = null; e.rejectCertificate() } }
                Button2 { visible: !!tab.certError && tab.certError.overridable; text: "Continue anyway"; flat: true; onClicked: { const e = tab.certError; tab.certError = null; e.acceptCertificate() } }
            }
        }
    }
}
