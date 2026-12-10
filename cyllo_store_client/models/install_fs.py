# -*- coding: utf-8 -*-
"""Filesystem steps of an install. Plain Python, no Odoo imports, so they can be
tested on real folders.

Nothing here uses sudo. Odoo writes into folders its own account may write to.
The one folder it unlocks is the data-directory placeholder Odoo itself creates
read-only (mode 0500) and that only its owner can make writable."""
import os
import pwd
import shutil
import stat


class InstallFsError(Exception):
    """A folder step could not be done; the message is meant for the user."""


def account_name(uid=None):
    """Name of the account Odoo runs as (the real user ID, not an env variable)."""
    uid = os.geteuid() if uid is None else uid
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return str(uid)


def writable_state(path):
    """('writable' | 'unlockable' | 'locked' | 'missing', owner_name)."""
    if not os.path.isdir(path):
        return 'missing', ''
    st = os.stat(path)
    owner = account_name(st.st_uid)
    if os.access(path, os.W_OK | os.X_OK):
        return 'writable', owner
    if st.st_uid == os.geteuid():
        return 'unlockable', owner
    return 'locked', owner


def unlock(path):
    """Make `path` writable for its owner. Returns the previous mode, to hand
    to restore(), or None if nothing had to change."""
    state, owner = writable_state(path)
    if state == 'writable':
        return None
    if state != 'unlockable':
        raise InstallFsError(
            "%s is %s; only its owner ('%s') can make it writable, and Odoo runs "
            "as '%s'." % (path, 'missing' if state == 'missing' else 'locked',
                          owner, account_name()))
    mode = stat.S_IMODE(os.stat(path).st_mode)
    os.chmod(path, mode | stat.S_IWUSR)
    return mode


def restore(path, mode):
    """Put back the mode unlock() returned (no-op for None)."""
    if mode is not None:
        os.chmod(path, mode)


def plan_modules(names, app_name, module_path):
    """Decide what to copy from an unpacked package.

    names        top-level module folders of the package
    app_name     technical name of the app being installed
    module_path  function: name -> folder of that module on this server, or None

    A module that already exists anywhere on the server is never copied, so a
    package can't shadow a core module (the data-directory folder is searched
    before the addons path). If the app itself exists, the package is refused.
    Returns (to_copy, skipped, problems).
    """
    to_copy, skipped, problems = [], [], []
    if app_name not in names:
        problems.append("The package does not contain the app folder '%s'." % app_name)
    for name in names:
        found = module_path(name)
        if name == app_name:
            if found:
                problems.append(
                    "'%s' is already on this server (%s). Open Apps, click Update "
                    "Apps List and install it from there, or remove that folder "
                    "first." % (name, found))
            else:
                to_copy.append(name)
        elif found:
            skipped.append(name)
        else:
            to_copy.append(name)
    return to_copy, skipped, problems


def place_modules(stage, target, names):
    """Move module folders from the staging folder into the target folder.
    Returns the names actually created (an existing folder is never touched)."""
    created = []
    for name in names:
        src, dst = os.path.join(stage, name), os.path.join(target, name)
        if os.path.islink(src) or not os.path.isdir(src) or os.path.lexists(dst):
            continue
        shutil.move(src, dst)
        created.append(name)
    return created


def ensure_on_path(path_list, path):
    """Append `path` to a module path list if it is missing (what Odoo itself
    does for the data-directory folder at startup). True if it was added."""
    wanted = os.path.realpath(path)
    if any(os.path.realpath(p) == wanted for p in path_list):
        return False
    path_list.append(path)
    return True
