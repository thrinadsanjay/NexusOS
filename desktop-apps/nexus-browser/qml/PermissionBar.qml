import QtQuick
import NexusBrowser

// "example.org wants to use your camera" with Allow / Block; remembers the answer per site.
InfoBar {
    id: pb
    property var window
    property var queue: []
    readonly property var head: queue.length ? queue[0] : null
    readonly property var names: ({ location: "know your location", camera: "use your camera", microphone: "use your microphone", "camera+microphone": "use your camera and microphone", notifications: "show notifications", screen: "see your screen", clipboard: "read your clipboard" })
    readonly property var icons: ({ location: "location", camera: "video", microphone: "mic", "camera+microphone": "video", notifications: "bell", screen: "screen", clipboard: "clipboard" })
    visible: !!head && !!window && head.tab === window.current
    iconName: head ? icons[head.key] : "info"
    text: head ? Browser.hostOf(head.permission.origin.toString()) + " wants to " + names[head.key] : ""
    actions: [{ label: "Block", primary: false }, { label: "Allow", primary: true }]
    function ask(tab, permission, key) { queue = queue.concat([{ tab: tab, permission: permission, key: key }]) }
    function answer(allow) {
        const h = head
        queue = queue.slice(1)
        if (!h) return
        for (const k of h.key.split("+")) Browser.setSiteSetting(h.permission.origin.toString(), k, allow ? "allow" : "block")
        allow ? h.permission.grant() : h.permission.deny()
    }
    onAction: i => answer(i === 1)
    onDismissed: { const h = head; queue = queue.slice(1); if (h) h.permission.deny() }
}
