/*
 * NexusOS: open applications on the launcher rail (existing users).
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Plasma runs each script in .../shells/org.kde.plasma.desktop/contents/updates/ once per user.
 * New layouts turn on "showRunning" for the lower launcher of the left rail (the one ending in
 * "All shortcuts"); this does the same for rails created by earlier NexusOS versions. Shortcuts
 * and every other setting stay as the user left them.
 */
panels().forEach(function (panel) {
    var launchers = panel.widgets("org.nexusos.launcher");
    if (launchers.length === 0) {
        return;
    }
    var target = launchers[launchers.length - 1];
    launchers.forEach(function (w) {
        w.currentConfigGroup = ["General"];
        if (String(w.readConfig("items", "")).indexOf("more") >= 0) {
            target = w;
        }
    });
    target.currentConfigGroup = ["General"];
    target.writeConfig("showRunning", true);
});
