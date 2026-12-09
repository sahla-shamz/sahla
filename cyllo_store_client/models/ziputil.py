# -*- coding: utf-8 -*-
"""Checks that a download really is a ZIP archive, and that the archive is
sane. Plain Python, no Odoo imports.

A name ending in .zip proves nothing, and a login page can arrive with a
200 status, so the response headers, the first bytes and the archive entries
are all checked."""
import re

ZIP_MAGIC = b'PK\x03\x04'
OK_CONTENT_TYPES = {'application/zip', 'application/x-zip-compressed',
                    'application/octet-stream', 'multipart/x-zip'}
MAX_FILES = 5000
MAX_UNPACKED = 500 * 1024 * 1024
_FILENAME_RE = re.compile(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', re.I)


def content_type_ok(value):
    main = (value or '').split(';')[0].strip().lower()
    return main in OK_CONTENT_TYPES


def filename_ok(disposition):
    """True if the response names no file, or names a .zip."""
    match = _FILENAME_RE.search(disposition or '')
    return match is None or match.group(1).strip().lower().endswith('.zip')


def looks_like_zip(head):
    """True if the first bytes are a ZIP local-file header."""
    return bytes(head[:4]) == ZIP_MAGIC


def check_archive(infos, max_files=MAX_FILES, max_unpacked=MAX_UNPACKED):
    """Problems found in `zipfile.ZipFile.infolist()`; empty list if fine."""
    problems = []
    infos = list(infos)
    if not infos:
        return ['the archive is empty']
    if len(infos) > max_files:
        problems.append('too many files (%d, limit %d)' % (len(infos), max_files))
    total = sum(info.file_size for info in infos)
    if total > max_unpacked:
        problems.append('unpacks to %d MB (limit %d MB)' % (
            total // 1024 // 1024, max_unpacked // 1024 // 1024))
    for info in infos:
        name = info.filename
        if info.flag_bits & 0x1:
            problems.append('encrypted entry: %s' % name)
        elif (info.external_attr >> 16) & 0o170000 == 0o120000:
            problems.append('symbolic link: %s' % name)
        elif ('\\' in name or '\x00' in name or name.startswith('/')
              or '..' in name.split('/')):
            problems.append('unsafe path: %s' % name)
        if len(problems) >= 5:
            break
    return problems
