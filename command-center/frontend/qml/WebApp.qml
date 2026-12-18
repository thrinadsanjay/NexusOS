import QtQuick
import QtQuick.Window
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtWebEngine
import Nexus.Design

// A Nexus Application's web interface in its own window (`nexus-center --app <id>`).
// It stays on the application's own origin: other links open in the default browser.
// Cookies and site data are kept per application under ~/.local/share/nexusos/webapps/<id>.
ApplicationWindow {
    id: window
    width: Math.min(1440, Math.max(960, Screen.desktopAvailableWidth * 0.8))
    height: Math.min(940, Math.max(640, Screen.desktopAvailableHeight * 0.85))
    minimumWidth: 640
    minimumHeight: 420
    visible: true
    title: view.title && view.title !== WebAppName ? WebAppName + " — " + view.title : WebAppName
    color: Theme.c.background

    // Screenshots and tests (same hook as Main.qml).
    function capture(path) { shell.grabToImage(result => result.saveToFile(path)) }
    function activateFromOutside(_unused) { window.show(); window.raise(); window.requestActivate() }

    function sameOrigin(url) {
        const a = String(WebAppUrl).match(/^(\w+:\/\/[^/]+)/), b = String(url).match(/^(\w+:\/\/[^/]+)/)
        return !!a && !!b && a[1] === b[1]
    }

    Shortcut { sequences: ["F5", "Ctrl+R"]; onActivated: view.reload() }
    Shortcut { sequence: "Alt+Left"; onActivated: view.goBack() }
    Shortcut { sequence: "Alt+Right"; onActivated: view.goForward() }
    Shortcut { sequences: ["Ctrl+Plus", "Ctrl+="]; onActivated: view.zoomFactor = Math.min(3, view.zoomFactor + 0.1) }
    Shortcut { sequence: "Ctrl+-"; onActivated: view.zoomFactor = Math.max(0.3, view.zoomFactor - 0.1) }
    Shortcut { sequence: "Ctrl+0"; onActivated: view.zoomFactor = 1 }

    WebEngineProfile {
        id: profile
        storageName: "nexus-webapp"
        persistentStoragePath: WebAppStorage
        cachePath: WebAppStorage + "/cache"
        httpCacheType: WebEngineProfile.DiskHttpCache
        persistentCookiesPolicy: WebEngineProfile.AllowPersistentCookies
    }

    Rectangle {
        id: shell
        anchors.fill: parent
        color: Theme.c.background
        ColumnLayout {
            anchors.fill: parent
            spacing: 0
            Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 44
        color: Theme.c.surface
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.c.border }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Theme.s2; anchors.rightMargin: Theme.s2
            spacing: 2
            NxIconButton { iconName: "back"; iconSize: 16; tip: "Back (Alt+Left)"; enabled: view.canGoBack; onClicked: view.goBack() }
            NxIconButton { iconName: "forward"; iconSize: 16; tip: "Forward (Alt+Right)"; enabled: view.canGoForward; onClicked: view.goForward() }
            NxIconButton { iconName: view.loading ? "x" : "refresh"; iconSize: 16; tip: view.loading ? "Stop" : "Reload (F5)"; onClicked: view.loading ? view.stop() : view.reload() }
            NxIconButton { iconName: "home"; iconSize: 16; tip: "Start page"; onClicked: view.url = WebAppUrl }
            Rectangle {
                Layout.fillWidth: true
                Layout.leftMargin: Theme.s2; Layout.rightMargin: Theme.s2
                implicitHeight: 30
                radius: 15
                color: Theme.c.background
                border.color: Theme.c.border
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12
                    spacing: 8
                    NxIcon { name: "lock"; size: 13 }
                    Text {
                        Layout.fillWidth: true
                        text: String(view.url)
                        elide: Text.ElideMiddle
                        color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall + 1
                    }
                    Text { visible: Math.abs(view.zoomFactor - 1) > 0.01; text: Math.round(view.zoomFactor * 100) + "%"; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                }
                Rectangle {   // load progress
                    visible: view.loading
                    anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.leftMargin: 10
                    height: 2; radius: 1
                    width: (parent.width - 20) * view.loadProgress / 100
                    color: Theme.c.accent
                }
            }
            NxButton {
                variant: "ghost"
                iconName: Win.inMenu ? "check" : "plus"
                text: Win.inMenu ? "In application menu" : "Add to application menu"
                onClicked: Win.setInMenu(!Win.inMenu)
            }
            NxIconButton { iconName: "external"; iconSize: 16; tip: "Open in the browser"; onClicked: Win.openExternally(String(view.url)) }
        }
    }

    WebEngineView {
        id: view
        Layout.fillWidth: true
        Layout.fillHeight: true
        profile: profile
        url: WebAppUrl
        settings.javascriptCanOpenWindows: false
        settings.localContentCanAccessRemoteUrls: false
        settings.fullScreenSupportEnabled: true
        onNavigationRequested: request => {
            if (!window.sameOrigin(request.url) && request.isMainFrame) {
                request.action = WebEngineNavigationRequest.IgnoreRequest
                Win.openExternally(String(request.url))
            }
        }
        onNewWindowRequested: request => {
            if (window.sameOrigin(request.requestedUrl)) view.url = request.requestedUrl
            else Win.openExternally(String(request.requestedUrl))
        }
        onFullScreenRequested: request => {
            request.accept()
            request.toggleOn ? window.showFullScreen() : window.showNormal()
        }
        // Camera, microphone, screen sharing and location stay off for embedded apps.
        onPermissionRequested: permission => permission.deny()
    }

        }

    // Shown when the application does not answer (stopped containers).
    Rectangle {
        anchors.fill: parent
        anchors.topMargin: 44
        visible: view.loadingStatus === WebEngineView.LoadFailedStatus
        color: Theme.c.background
        ColumnLayout {
            anchors.centerIn: parent
            spacing: Theme.s3
            NxIcon { Layout.alignment: Qt.AlignHCenter; name: "warn"; size: 34; color: Theme.c.warning }
            Text { Layout.alignment: Qt.AlignHCenter; text: WebAppName + " is not answering"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: 20; font.weight: Font.DemiBold }
            Text { Layout.alignment: Qt.AlignHCenter; text: "Start it in Nexus Applications, then reload. (" + WebAppUrl + ")"; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                NxButton { text: "Reload"; variant: "primary"; onClicked: view.reload() }
                NxButton { text: "Command Center"; onClicked: Win.openCommandCenter() }
            }
        }
    }
    }
}
