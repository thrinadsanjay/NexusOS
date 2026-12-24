import QtQuick
import NexusSoftware

Menu2 {
    id: sm
    property var fm: null
    title: "Sort by"
    MenuItem2 { text: "Name"; checkable: true; checked: sm.fm && sm.fm.sortKey === "name"; onTriggered: sm.fm.setSort("name", sm.fm.sortDescending) }
    MenuItem2 { text: "Date modified"; checkable: true; checked: sm.fm && sm.fm.sortKey === "mtime"; onTriggered: sm.fm.setSort("mtime", true) }
    MenuItem2 { text: "Type"; checkable: true; checked: sm.fm && sm.fm.sortKey === "kind"; onTriggered: sm.fm.setSort("kind", false) }
    MenuItem2 { text: "Size"; checkable: true; checked: sm.fm && sm.fm.sortKey === "size"; onTriggered: sm.fm.setSort("size", true) }
    Sep {}
    MenuItem2 { text: "Ascending"; checkable: true; checked: sm.fm && !sm.fm.sortDescending; onTriggered: sm.fm.setSort(sm.fm.sortKey, false) }
    MenuItem2 { text: "Descending"; checkable: true; checked: sm.fm && sm.fm.sortDescending; onTriggered: sm.fm.setSort(sm.fm.sortKey, true) }
}
