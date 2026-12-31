"""User menu: session actions go to the desktop's own D-Bus services; the profile page is a
hidden module that reuses the Users & Sign-in page in profile mode."""

import json
from pathlib import Path

from nexus_center import session

ROOT = Path(__file__).resolve().parents[1]


def test_session_actions_use_plasma_and_logind():
    calls = []
    for action in ("lock", "switch-user", "suspend", "logout", "restart", "shutdown"):
        assert session.run(action, lambda c: calls.append(c) or "") == ""
    by = {c.method: c for c in calls}
    # log out, restart and shut down go through Plasma's confirmation, never straight to logind
    assert {by[m].service for m in ("promptLogout", "promptReboot", "promptShutDown")} == {"org.kde.LogoutPrompt"}
    assert by["Lock"].service == "org.freedesktop.ScreenSaver"
    assert by["Suspend"].bus == "system" and by["Suspend"].args == (True,)  # interactive: polkit may ask
    assert all(c.bus == "session" for c in calls if c.method != "Suspend")


def test_session_action_errors_are_returned():
    assert session.run("reboot-now", lambda c: "") == "unknown action 'reboot-now'"
    assert session.run("lock", lambda c: "org.freedesktop.ScreenSaver is not running") == (
        "org.freedesktop.ScreenSaver is not running"
    )


def test_profile_module_is_hidden_and_reuses_the_users_page():
    meta = json.loads((ROOT / "modules/profile/module.json").read_text())
    assert meta["sidebar"] is False
    assert (ROOT / "modules/profile" / meta["controller"]).resolve() == (ROOT / "modules/users/controller.py").resolve()
    page = (ROOT / "modules/profile/Page.qml").read_text()
    assert 'import "../users" as Users' in page and 'mode: "profile"' in page


def test_user_menu_entries():
    qml = (ROOT / "frontend/qml/Main.qml").read_text()
    start = qml.index("id: userMenu")
    menu = qml[start : qml.index("id: navMenu", start)]
    for action in ("lock", "switch-user", "suspend", "logout", "restart", "shutdown"):
        assert f'App.sessionAction("{action}")' in menu
    assert 'window.navigate("profile")' in menu and 'window.navigate("users")' in menu


def test_security_signin_tiles_open_where_they_are_changed():
    import re

    qml = (ROOT / "modules/security/Page.qml").read_text()
    tab = qml[
        qml.index("readonly property var si: d.signin") : qml.index(
            "// ---------------------------------------------------------------- SSH"
        )
    ]
    rows = re.findall(r'target: "(\w+)";? ?(?:\n\s*)?title: "([^"]+)"', tab)
    assert {t for t, _ in rows} == {"users", "profile"}
    assert {name for _, name in rows} >= {
        "Lockout after wrong passwords",
        "Password rules",
        "Fingerprint",
        "Security key",
        "Face unlock",
        "Phone Key",
    }
    assert (
        "enabled: tileRow.clickable" in qml and "App.navigate(tileRow.target, tileRow.intent)" in qml
    )  # the tile is the button
