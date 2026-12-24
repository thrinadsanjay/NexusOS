import QtQuick
import QtQuick.Controls.Basic as B
import NexusBrowser

StyledMenu {
    id: tabMenuRoot
    property var window
    property string uid: ""
    readonly property int idx: window ? window.indexOf(uid) : -1
    readonly property var entry: idx >= 0 ? window.tabModelRef.get(idx) : null
    readonly property var tab: window ? window.tabObj(uid) : null
    function popupFor(u) { uid = u; popup() }

    B.MenuItem { text: "New tab to the right"; onTriggered: tabMenuRoot.window.openTab("nexus://newtab", false, { index: tabMenuRoot.idx + 1, group: tabMenuRoot.entry ? tabMenuRoot.entry.group : "" }) }
    B.MenuItem { text: "Reload"; enabled: !!tabMenuRoot.tab && !tabMenuRoot.tab.internal; onTriggered: tabMenuRoot.tab.reload(false) }
    B.MenuItem { text: "Duplicate"; onTriggered: tabMenuRoot.window.openTab(tabMenuRoot.tab.address, true, { index: tabMenuRoot.idx + 1, group: tabMenuRoot.entry ? tabMenuRoot.entry.group : "" }) }
    B.MenuItem { text: tabMenuRoot.entry && tabMenuRoot.entry.pinned ? "Unpin" : "Pin"; onTriggered: tabMenuRoot.window.setPinned(tabMenuRoot.uid, !tabMenuRoot.entry.pinned) }
    B.MenuItem { text: tabMenuRoot.tab && tabMenuRoot.tab.muted ? "Unmute site" : "Mute site"; enabled: !!tabMenuRoot.tab && !!tabMenuRoot.tab.view; onTriggered: tabMenuRoot.tab.view.audioMuted = !tabMenuRoot.tab.view.audioMuted }
    B.MenuSeparator { contentItem: Rectangle { implicitHeight: 1; color: Theme.c.border } }
    StyledMenu {
        id: groupSub
        title: "Add to group"
        enabled: !!tabMenuRoot.entry && !tabMenuRoot.entry.pinned
        B.MenuItem { text: "New group"; onTriggered: tabMenuRoot.window.addToGroup(tabMenuRoot.uid, tabMenuRoot.window.newGroupName()) }
        Instantiator {
            model: Object.keys(tabMenuRoot.window ? tabMenuRoot.window.groups : {})
            delegate: B.MenuItem { required property string modelData; text: modelData; onTriggered: tabMenuRoot.window.addToGroup(tabMenuRoot.uid, modelData) }
            onObjectAdded: (i, o) => groupSub.insertItem(i + 1, o)
            onObjectRemoved: (i, o) => groupSub.removeItem(o)
        }
    }
    B.MenuItem { text: "Remove from group"; visible: !!tabMenuRoot.entry && tabMenuRoot.entry.group !== ""; height: visible ? implicitHeight : 0; onTriggered: tabMenuRoot.window.removeFromGroup(tabMenuRoot.uid) }
    B.MenuItem { text: "Move to new window"; enabled: !tabMenuRoot.window || !tabMenuRoot.window.isPrivate; onTriggered: { const u = tabMenuRoot.tab.address; tabMenuRoot.window.closeTab(tabMenuRoot.uid); App.newWindowWith([u]) } }
    B.MenuSeparator { contentItem: Rectangle { implicitHeight: 1; color: Theme.c.border } }
    B.MenuItem { text: "Close other tabs"; onTriggered: tabMenuRoot.window.visibleTabs().filter(u => u !== tabMenuRoot.uid && !tabMenuRoot.window.tabModelRef.get(tabMenuRoot.window.indexOf(u)).pinned).forEach(u => tabMenuRoot.window.closeTab(u)) }
    B.MenuItem { text: "Close"; onTriggered: tabMenuRoot.window.closeTab(tabMenuRoot.uid) }
}
