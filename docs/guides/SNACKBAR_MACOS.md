# Install Snackbar on macOS

Use the uCore checkout and its own backend environment. If uCore is not
installed yet, follow [Install uCore on macOS](INSTALL_MACOS.md) first (it owns
the supported install path and what `scripts/setup.sh` does), then follow the
[quickstart](QUICKSTART.md). See [Recovery](RECOVERY.md) for symptom-led fixes
and the [backend environment guide](BACKEND_ENVIRONMENT.md) for maintainer
environment repair.

## Popcorn menu bar

Run from the uCore checkout in Terminal:

```sh
bash scripts/install_ucore_menu_launchd.sh
launchctl print "gui/$(id -u)/com.udos.ucore-menu"
```

Open the Popcorn icon in the menu bar. Choose **Clipboard → Open Full Clipboard
History**, or press **Control–Command–V** to open the quick browser. If the
shortcut is unavailable, use the menu and check the macOS privacy settings for
the process running uCore Menu. Set `UCORE_CLIPBOARD_SHORTCUT` when running
the installer to override the default, using a value such as `ctrl+opt+v`.

The uCore menu LaunchAgent starts at login. To remove it, run
`bash scripts/install_ucore_menu_launchd.sh --uninstall`.

## Safari web app

On macOS Sonoma or later, with frontend dependencies installed and the
[local certificate prerequisites](../ENGINEERING_TOOLCHAIN.md#standalone-web-app-safari-add-to-dock) met, run:

```sh
bash scripts/enable-engineering-https.sh install
```

In Safari, choose **File → Add to Dock**. Name the app **uCore** and review the
diamond icon before clicking **Add**. Click the icon in the dialog to choose
`frontend-vue/public/icon-1024.png` if Safari shows a generic preview. To update
an existing app, use **Settings → General → Icon** inside the web app.
[Apple’s Safari web app guide](https://support.apple.com/en-ca/104996)

Keep the local HTTPS server running while using the web app. After a reboot,
run `bash scripts/enable-engineering-https.sh start` before opening it. The
web app's **Snackbar → Install** tab contains the local installer URL and
the downloadable icon. Move the Safari web app to the Trash from your home
Applications folder to remove it.

## Customize the Snackbar menu

Open **Snackbar → Customize Popcorn menu** as the Mac’s owner or wizard.
Rename, hide, or reorder Open UI Hub, Services Health, SnackMachine, and
Clipboard, then choose **Save menu**. Popcorn applies changes on its next
refresh, within about 30 seconds. **Restore defaults** stages the original
layout for your next save. The preferences are shared on this Mac and live
in `$UDOS_HOME/runtime/popcorn-menu.json`. Removing that file restores the
default menu at the next refresh.

## Browse and record copies

Open **Snackbar → Clipboard** or use the Popcorn shortcut. Swipe the card left
for an older copy or right for a newer copy. The Older and Newer buttons and
Left/Right arrow keys do the same. Press Enter on the focused card or choose
**Use for next paste**, then switch to the destination app and paste normally.

Use **Capture current text** for a single copy, or enable **Popcorn → Clipboard
→ Record New Copies** to capture new macOS text copies while the menu runs.
**Pause Copy History** stops background capture. Automatic capture skips
pasteboard entries marked concealed, transient, or generated, and text larger
than 256 KiB. A password manager or other app must mark a copy for the filter
to recognize it.

**Manage history** has search, pinning, item removal, and a confirmation step
for clearing unpinned history. The panel shows up to 100 recent entries.
Automatic maintenance keeps up to 500 unpinned items for 30 days by default.
History is local. New installations store it under
`$UDOS_HOME/runtime/clipboard`. Existing installations continue to use their
database in `~/Library/Application Support/Snackbar`. History removal hides
items from the active feed. Older database rows and journal entries may still
contain the original text.
