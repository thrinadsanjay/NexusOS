import QtQuick
import QtWebEngine
import NexusBrowser

// Not a window: holds the two profiles (normal and private) and creates browser windows.
QtObject {
    id: root
    property var windows: []

    property WebEngineProfile normalProfile: WebEngineProfile {
        objectName: "normalProfile"
        storageName: "default"
        persistentStoragePath: App.storagePath
        cachePath: App.cachePath
        httpCacheType: WebEngineProfile.DiskHttpCache
        persistentCookiesPolicy: WebEngineProfile.AllowPersistentCookies
        persistentPermissionsPolicy: WebEngineProfile.AskEveryTime
        httpAcceptLanguage: Browser.settings.languages
        spellCheckEnabled: Browser.settings.spellcheck
        spellCheckLanguages: [Browser.settings.languages.split(",")[0] || "en-US"]
        onDownloadRequested: download => Browser.startDownload(download, "")
    }
    property WebEngineProfile privateProfile: WebEngineProfile {
        objectName: "privateProfile"
        offTheRecord: true
        persistentPermissionsPolicy: WebEngineProfile.AskEveryTime
        httpAcceptLanguage: Browser.settings.languages
        onDownloadRequested: download => Browser.startDownload(download, "")
    }

    function installScripts(profile) {
        const s = WebEngine.script()
        s.name = "nexus-login"
        s.sourceCode = App.loginScript
        s.injectionPoint = WebEngineScript.DocumentReady
        s.worldId = WebEngineScript.ApplicationWorld
        s.runsOnSubFrames = false
        profile.userScripts.insert(s)
    }
    Component.onCompleted: installScripts(normalProfile)

    property Component windowComponent: Component { BrowserWindow {} }

    function newWindow(isPrivate, urls) {
        const w = windowComponent.createObject(null, { isPrivate: isPrivate, profile: isPrivate ? privateProfile : normalProfile, startUrls: urls || [] })
        windows = windows.concat([w])
        w.closing.connect(() => { windows = windows.filter(x => x !== w); App.windowClosed(isPrivate, windows.filter(x => x.isPrivate).length) })
        w.show()
        w.raise()
        w.requestActivate()
        return w
    }
    function openUrls(urls, inNewWindow) {
        const normal = windows.filter(w => !w.isPrivate)
        if (inNewWindow || normal.length === 0) return newWindow(false, urls)
        const w = normal[normal.length - 1]
        for (const u of urls) w.openTab(u, false)
        w.raise(); w.requestActivate()
        return w
    }
    function saveSession() {
        const normal = windows.filter(w => !w.isPrivate)
        if (normal.length) Browser.saveSession(normal[normal.length - 1].sessionTabs())
    }
    property Connections browserConn: Connections {
        target: Browser
        function onOpenUrlsRequested(urls, newWin) { root.openUrls(urls, newWin) }
        function onClearCacheRequested() { root.normalProfile.clearHttpCache() }
    }
}
