# cyllo_store_client

Browse and install **verified** apps from apps.cyllo.com, on **Cyllo Cloud and self-hosted
servers** (one module). Replaces `cyllo_store_onpremise`: uninstall that module first.

## What a user sees
1. Apps page, left panel, **Cyllo App Store**. Cards show the Verified mark, what the app
   needs (`Needs: xlsxwriter ✔, wkhtmltopdf ✘`) and **Activate** or **Installed**.
2. **Activate** opens a consent dialog, every time:
   - **Install to**: *Data directory* (default), *Another folder from addons_path*, or
     *Manual*.
   - Server checks (below), the notice, and a tick box. Accepting records the consent with
     the app, the mode and the folder.
3. The install runs. In manual mode the user gets the checked package and the steps.

## Where apps go
| Mode | Folder | Notes |
|---|---|---|
| Data directory (default) | `<data_dir>/addons/<series>` | Next to the filestore. Odoo adds this folder to its module path at every start, so apps are found after a restart with no `odoo.conf` change. Odoo creates it read-only (0500); the module unlocks it for the copy and locks it again. Only its owner can do that |
| Another folder | one of the `addons_path` folders (Odoo's own excluded) | Must already be writable by the user running Odoo. Never chmod-ed by the module |
| Manual | none | Nothing is written. The package is downloaded, fully checked, and offered as a file with the steps |

No `sudo`, no server password: the module only writes where Odoo's own account may write.
If a folder can't be used, the dialog offers **Use manual mode instead**.

## Checks, before anything is written
- Signed in with Cyllo (the login hands the instance a short-lived download token).
- Store address is `https` (`http` only for localhost); redirects are not followed.
- Free disk space, store reachable.
- Requirements: Odoo modules, Python packages and programs the app (and its bundled modules)
  need. Missing ones are listed with the fix (`pip install x`). Nothing is installed
  automatically.
- The download is a ZIP: status, `Content-Type`, `.zip` name, `PK` signature, valid archive;
  no symbolic links, encrypted entries or `../` paths; file-count and unpacked-size limits.
- A module that already exists anywhere on the server is **never copied** (the data-directory
  folder is searched before the addons path, so a package could otherwise shadow a core
  module). If the app itself already exists the install is refused.

## Settings (System Parameters)
| Key | Default | |
|---|---|---|
| `cyllo_store.base_url` | `https://apps.cyllo.com` | store address |
| `cyllo_store.installs_enabled` | `True` | `False` switches installs off |
| `cyllo_store.install_mode` | `data_dir` | saved from the dialog (`data_dir` / `custom`) |
| `cyllo_store.addons_dir` | not set | saved folder for the custom mode |

## Audit
Settings > Cyllo App Store: **Install Log** (user, app, mode, folder, folders created, folders
skipped, result) and **Install Consents**. Both are read-only.

## Not included
Updating an installed app (existing folders are never overwritten), uninstalling files,
automatic `pip install`, signed packages.
