# -*- coding: utf-8 -*-
"""Dependency checks for downloaded apps. Plain Python, no Odoo imports.

Manifests come from a downloaded archive, so they are never executed:
they are parsed with ast.literal_eval, like Odoo itself does.
"""
import ast
import importlib.metadata
import importlib.util
import os
import re
import shutil

NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.\-]{0,99}$')
MODULE_RE = re.compile(r'^[a-z0-9_]+$')
MAX_MANIFEST_BYTES = 1024 * 1024


def clean_names(values):
    """Keep only plausible package, program and module names."""
    if isinstance(values, str):
        values = [values]
    out = []
    for value in values or []:
        if isinstance(value, str) and NAME_RE.match(value) and value not in out:
            out.append(value)
    return out


def read_manifest(folder):
    """The manifest dict of a module folder, or None if missing or invalid."""
    path = os.path.join(folder, '__manifest__.py')
    try:
        if os.path.getsize(path) > MAX_MANIFEST_BYTES:
            return None
        with open(path, encoding='utf-8') as handle:
            data = ast.literal_eval(handle.read())
    except (OSError, ValueError, SyntaxError, MemoryError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def requirements_of(manifest):
    """{'modules': [...], 'python': [...], 'bin': [...]} declared by a manifest."""
    external = manifest.get('external_dependencies')
    external = external if isinstance(external, dict) else {}
    return {
        'modules': clean_names(manifest.get('depends')),
        'python': clean_names(external.get('python')),
        'bin': clean_names(external.get('bin')),
    }


def python_dep_ok(name):
    """True if the Python package is installed. Manifests may list either the
    distribution name or the import name, so both are tried."""
    if not NAME_RE.match(name or ''):
        return False
    try:
        importlib.metadata.version(name)
        return True
    except importlib.metadata.PackageNotFoundError:
        pass
    except Exception:  # broken metadata: fall through to the import check
        pass
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError, AttributeError):
        return False


def bin_dep_ok(name):
    return bool(NAME_RE.match(name or '')) and shutil.which(name) is not None


def module_folders(folder):
    """Top-level module folders of an extracted archive."""
    try:
        entries = sorted(os.listdir(folder))
    except OSError:
        return []
    return [e for e in entries
            if MODULE_RE.match(e)
            and os.path.isdir(os.path.join(folder, e))
            and not os.path.islink(os.path.join(folder, e))]


def check_bundle(folder, module_exists, skip=(),
                 python_ok=python_dep_ok, bin_ok=bin_dep_ok):
    """Check every module of an extracted archive before anything is copied.

    `module_exists(name)` says whether a module is already on the server.
    Modules in `skip` (already on the server) are not checked.
    Returns {'manifest': [...], 'modules': {dep: [needed by]},
             'python': {dep: [needed by]}, 'bin': {dep: [needed by]}}.
    """
    names = module_folders(folder)
    bundle = set(names)
    problems = {'manifest': [], 'modules': {}, 'python': {}, 'bin': {}}
    for name in names:
        if name in skip:
            continue
        manifest = read_manifest(os.path.join(folder, name))
        if manifest is None:
            problems['manifest'].append(name)
            continue
        required = requirements_of(manifest)
        for dep in required['modules']:
            if dep not in bundle and not module_exists(dep):
                problems['modules'].setdefault(dep, []).append(name)
        for dep in required['python']:
            if not python_ok(dep):
                problems['python'].setdefault(dep, []).append(name)
        for dep in required['bin']:
            if not bin_ok(dep):
                problems['bin'].setdefault(dep, []).append(name)
    return problems


def missing_requirements(required, module_exists,
                         python_ok=python_dep_ok, bin_ok=bin_dep_ok):
    """What from a requirements dict (as sent by the store) is missing."""
    required = required if isinstance(required, dict) else {}
    return {
        'modules': [m for m in clean_names(required.get('modules'))
                    if not module_exists(m)],
        'python': [p for p in clean_names(required.get('python'))
                   if not python_ok(p)],
        'bin': [b for b in clean_names(required.get('bin'))
                if not bin_ok(b)],
    }
