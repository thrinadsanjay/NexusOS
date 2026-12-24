import QtQuick
import NexusFiles.Backend
import NexusSoftware

Menu2 {
    id: vm
    property Item pane: null
    title: "View"
    MenuItem2 { text: "Details"; checkable: true; checked: vm.pane && vm.pane.viewMode !== "icons"; shortcutText: "Ctrl+1"; onTriggered: window.setView("details") }
    MenuItem2 { text: "Large icons"; checkable: true; checked: vm.pane && vm.pane.viewMode === "icons"; shortcutText: "Ctrl+2"; onTriggered: window.setView("icons") }
    Sep {}
    MenuItem2 { text: "Hidden files"; checkable: true; checked: vm.pane && vm.pane.model.showHidden; shortcutText: "Ctrl+H"; onTriggered: window.toggleHidden() }
    MenuItem2 { text: "Details pane"; checkable: true; checked: window.previewOn; shortcutText: "Alt+P"; onTriggered: window.togglePreview() }
    MenuItem2 { text: "Navigation pane"; checkable: true; checked: window.navOn; onTriggered: window.toggleNav() }
}
