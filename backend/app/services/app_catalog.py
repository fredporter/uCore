"""Maintained integration recommendations, tied to actual host capabilities."""

import platform


def catalog():
    host = {"Darwin": "macos", "Linux": "linux"}.get(
        platform.system(), "other"
    )
    apps = [
        {
            "id": "macos-apps",
            "name": "macOS local apps",
            "platforms": ["macos"],
            "points": ["Contacts", "Calendar", "Mail", "Reminders", "Notes"],
            "mode": "native-bridge",
            "available": True,
            "description": "Use Internet Accounts for Apple and Google accounts. macOS owns account authentication and cloud sync.",
            "url": "https://support.apple.com/guide/mac-help/mh35705/mac",
        },
        {
            "id": "evolution",
            "name": "Evolution + GNOME Online Accounts",
            "platforms": ["linux"],
            "points": ["Contacts", "Calendar", "Tasks", "Mail"],
            "mode": "app-managed-sync",
            "available": False,
            "description": "Recommended Linux account hub. The app handles Google/CalDAV/CardDAV sync. A live Evolution Data Server bridge is not implemented in uDOS yet.",
            "url": "https://apps.gnome.org/Evolution/",
        },
        {
            "id": "thunderbird",
            "name": "Thunderbird",
            "platforms": ["linux"],
            "points": ["Mail"],
            "mode": "eml-import",
            "available": True,
            "description": "Import a saved Thunderbird message (.eml) through Snackbar. Thunderbird owns account sync.",
            "url": "https://www.thunderbird.net/",
        },
        {
            "id": "safari",
            "name": "Safari",
            "platforms": ["macos"],
            "points": ["Bookmarks", "Favourites", "Reading List"],
            "mode": "html-import-export",
            "available": True,
            "description": "Import an exported Bookmarks.html, including Reading List. Export local links for manual browser import. Safari manages iCloud sync.",
            "url": "https://support.apple.com/guide/safari/ibrwebf10132/mac",
        },
        {
            "id": "firefox",
            "name": "Firefox",
            "platforms": ["linux", "macos"],
            "points": ["Bookmarks"],
            "mode": "html-import-export",
            "available": True,
            "description": "Use a bookmark HTML export. Firefox manages its own account sync.",
            "url": "https://www.mozilla.org/firefox/new/",
        },
        {
            "id": "chrome",
            "name": "Chrome",
            "platforms": ["linux", "macos"],
            "points": ["Bookmarks"],
            "mode": "html-import-export",
            "available": True,
            "description": "Use a bookmark HTML export. Chrome manages its own Google account sync; Reading List export coverage differs.",
            "url": "https://www.google.com/chrome/",
        },
        {
            "id": "drive-linux",
            "name": "Google Apps & Drive folder",
            "platforms": ["linux"],
            "points": ["Docs", "Sheets", "Slides", "Files"],
            "mode": "folder-workflow",
            "available": True,
            "description": "Open Google Apps in your browser. Configure a locally synced folder with uCoreLinux to archive files in the Vault.",
            "url": "https://drive.google.com/",
        },
        {
            "id": "drive",
            "name": "Google Drive for desktop",
            "platforms": ["macos"],
            "points": ["Files"],
            "mode": "folder-workflow",
            "available": False,
            "description": "Optional app-managed file mirroring. Choose files available offline; .gdoc/.gsheet shortcuts are not full document content. Use the local file handoff in Snackbar.",
            "url": "https://www.google.com/drive/download/",
        },
    ]
    return {
        "platform": host,
        "reviewed": "2026-11-09",
        "coordinator": "snackbar",
        "apps": [a for a in apps if host in a["platforms"]],
    }
