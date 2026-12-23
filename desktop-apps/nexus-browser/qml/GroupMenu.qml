import QtQuick
import QtQuick.Controls.Basic as B
import NexusBrowser

StyledMenu {
    id: groupMenuRoot
    property var window
    property string name: ""
    function popupFor(n) { name = n; nameField.text = n; popup() }
    B.MenuItem {
        height: 44
        contentItem: B.TextField {
            id: nameField
            color: Theme.c.text; font.pixelSize: Theme.fontBody
            background: Rectangle { radius: 6; color: Theme.c.field; border.color: nameField.activeFocus ? Theme.c.accent : Theme.c.border }
            onAccepted: {
                const n = text.trim()
                if (n && n !== groupMenuRoot.name && !groupMenuRoot.window.groups[n]) {
                    const g = groupMenuRoot.window.groups[groupMenuRoot.name]
                    for (let i = 0; i < groupMenuRoot.window.tabModelRef.count; i++)
                        if (groupMenuRoot.window.tabModelRef.get(i).group === groupMenuRoot.name) groupMenuRoot.window.tabModelRef.setProperty(i, "group", n)
                    groupMenuRoot.window.setGroup(n, g); groupMenuRoot.window.pruneGroups()
                }
                groupMenuRoot.close()
            }
        }
    }
    B.MenuItem {
        height: 36
        contentItem: Row {
            spacing: 8; leftPadding: 4
            Repeater {
                model: groupMenuRoot.window ? groupMenuRoot.window.groupColors : []
                delegate: Rectangle {
                    required property string modelData
                    width: 22; height: 22; radius: 11; color: modelData
                    border.width: groupMenuRoot.window.groups[groupMenuRoot.name] && groupMenuRoot.window.groups[groupMenuRoot.name].color === modelData ? 2 : 0
                    border.color: Theme.c.text
                    MouseArea { anchors.fill: parent; onClicked: groupMenuRoot.window.setGroup(groupMenuRoot.name, { color: parent.modelData }) }
                }
            }
        }
    }
    B.MenuItem { text: groupMenuRoot.window && groupMenuRoot.window.groups[groupMenuRoot.name] && groupMenuRoot.window.groups[groupMenuRoot.name].collapsed ? "Expand" : "Collapse"; onTriggered: groupMenuRoot.window.setGroup(groupMenuRoot.name, { collapsed: !groupMenuRoot.window.groups[groupMenuRoot.name].collapsed }) }
    B.MenuItem { text: "New tab in group"; onTriggered: { let last = 0; for (let i = 0; i < groupMenuRoot.window.tabModelRef.count; i++) if (groupMenuRoot.window.tabModelRef.get(i).group === groupMenuRoot.name) last = i; groupMenuRoot.window.openTab("nexus://newtab", false, { index: last + 1, group: groupMenuRoot.name }) } }
    B.MenuItem { text: "Ungroup"; onTriggered: { for (let i = 0; i < groupMenuRoot.window.tabModelRef.count; i++) if (groupMenuRoot.window.tabModelRef.get(i).group === groupMenuRoot.name) groupMenuRoot.window.tabModelRef.setProperty(i, "group", ""); groupMenuRoot.window.pruneGroups() } }
    B.MenuItem { text: "Close group"; onTriggered: groupMenuRoot.window.closeGroup(groupMenuRoot.name) }
}
