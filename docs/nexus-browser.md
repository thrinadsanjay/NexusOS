# Nexus Browser

The NexusOS web browser (`nexus-browser` package, `org.nexusos.Browser`). It is a Qt 6 / QML
application in the NexusOS design language. Web pages are rendered by
[Qt WebEngine](https://doc.qt.io/qt-6/qtwebengine-index.html) (Chromium) from the
distribution's packages; no browser engine code is copied into the repository. It replaces
Falkon as the default browser of the desktop image.

```bash
nexus-browser                       # restore the last session, or a new tab
nexus-browser kde.org "plasma 6"    # open an address and a search
nexus-browser --private             # a private window
nexus-browser --new-window URL
```

One process serves every window. Links opened from other applications become tabs in the
running browser (D-Bus `org.nexusos.Browser.OpenUrls`).

## What it does

| Area | Features |
|------|----------|
| Search | DuckDuckGo by default. Google, Bing, Brave Search, Startpage, Ecosia and Wikipedia in Settings → Search. The address bar completes from bookmarks first, then history. |
| Tabs | Horizontal or vertical (toolbar button or Settings → Appearance). Pin, mute, duplicate, move to a new window; tab groups with a name and colour that collapse to one label; drag to reorder; reopen closed tabs (Ctrl+Shift+T). Sessions are restored, including pinned tabs and groups. |
| Privacy | Tracker and ad blocking with EasyList and EasyPrivacy (updated weekly from easylist.to; a built-in list of well-known trackers works offline), per-site off switch. HTTPS upgrade with a fallback for sites without HTTPS. Do Not Track and Global Privacy Control. Third-party cookies blocked. The shield shows the count for the page; the new tab page shows the week's total. |
| Site panel | The lock or shield opens compact permission tiles (camera, microphone, location, notifications, pop-ups, screen sharing). Tap a tile to cycle Ask → Allow → Block. The panel also clears the site's cookies or forgets the site. |
| Private windows | Purple window with their own off-the-record storage: no history, and cookies and cache are deleted when the last private window closes. Downloads and bookmarks are kept. |
| Downloads | Saved to the XDG Downloads folder. Programs and disguised files (`report.pdf.exe`) and anything over plain HTTP from the internet are **held** in a private quarantine folder until you choose Keep. |
| Passwords | Saved only in KDE Wallet (Secret Service), never in the browser's files. The browser offers to save after a sign-in; it fills a login only when you pick it from the key icon. CSV import from other browsers. |
| Bookmarks and history | Bookmarks bar (never, on the new tab page, or always), folders, editing, search; history by day with search and clearing by hour, day, week or everything. |
| New tab page | Search, top and pinned sites, the Nexus Applications you run in Command Center (name, address and status), and the week's protection numbers. |
| Appearance | Follow NexusOS, Dark, Light or High contrast; accent colour; dark pages (forced dark mode); compact toolbar; default zoom and per-site zoom. Page fonts follow the system fonts (System Settings → Fonts). |
| More | Built-in PDF viewer, find in page, save as PDF or MHTML, developer tools, full screen, spell checking, preferred languages, import of bookmarks and history from Firefox, Chrome, Chromium, Brave, Edge, Vivaldi and Falkon, and "Make default" (`xdg-settings`). |

## Keyboard

| Key | Action | Key | Action |
|-----|--------|-----|--------|
| Ctrl+T / Ctrl+W | New tab / close tab | Ctrl+Shift+T | Reopen closed tab |
| Ctrl+Tab / Ctrl+Shift+Tab | Next / previous tab | Ctrl+1 … Ctrl+9 | Go to tab |
| Ctrl+L / F6 / Alt+D | Address bar | Ctrl+R / F5 | Reload (Shift: bypass cache) |
| Alt+← / Alt+→ | Back / forward | Alt+Home | New tab page |
| Ctrl+D | Bookmark the page | Ctrl+Shift+B | Bookmarks bar always / on new tab |
| Ctrl+H / Ctrl+J / Ctrl+Shift+O | History / Downloads / Bookmarks | Ctrl+, | Settings |
| Ctrl+F / F3 / Shift+F3 | Find / next / previous | Ctrl+= / Ctrl+- / Ctrl+0 | Zoom |
| Ctrl+N / Ctrl+Shift+N | New window / private window | F11 | Full screen |
| Ctrl+P / Ctrl+S | Save as PDF / save page | F12 / Ctrl+Shift+I | Developer tools |
| Ctrl+U | View source | Esc | Stop loading, close find bar |

## Data and privacy

* Browser data is in `~/.local/share/nexus-browser` (`browser.db`, mode 0600; the engine's
  cookies and storage under `engine/`). The cache and the filter lists are in
  `~/.cache/nexus-browser`. Held downloads wait in `~/.cache/nexus-browser/quarantine` (0700).
* Passwords are kept in KDE Wallet under the attributes `application=nexus-browser`, the site
  origin and the user name. The browser keeps none on disk; a password offered for saving stays
  in memory only until you answer.
* The sign-in helper runs in an isolated script world that pages cannot see, and its messages
  carry a per-session secret, so a page cannot fake a "save this password" prompt or read saved
  logins. Logins are filled only for the site's own origin and only when you choose one.
* The only automatic network requests besides the pages you open are the weekly filter-list
  downloads from easylist.to (off when tracker blocking is off). No telemetry.
* "Clear when closing" removes history, cookies and cache when the browser quits.

## Development

```bash
cd desktop-apps/nexus-browser
python3 -m nexus_browser https://kde.org          # run from the source tree
python3 -m pytest tests                          # unit tests and a windowed smoke run
NEXUS_BROWSER_DATA=/tmp/nb NEXUS_BROWSER_CACHE=/tmp/nbc python3 -m nexus_browser   # throwaway profile
```

* `NEXUS_BROWSER_OFFLINE=1` skips the filter-list download, `NEXUS_BROWSER_DEBUG=1` prints QML
  warnings, `NEXUS_BROWSER_MULTI=1` starts a separate instance instead of handing over to a
  running one.
* As root (CI containers only) Chromium needs `QTWEBENGINE_CHROMIUM_FLAGS=--no-sandbox`. The
  application never sets it.
* Layout: `nexus_browser/` (Python: storage, tracker rules, imports, passwords, the QML
  controller), `qml/` (windows, tabs, panels and the `nexus://` pages), `qml/NexusBrowser/`
  (theme, icons and controls).
