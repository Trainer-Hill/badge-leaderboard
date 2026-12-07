"""Soft-delete (and restore) events and badges.

Nothing is ever deleted from a data file. Removing a record stamps it with
``removed: true`` plus who removed it and when; every read path that feeds the
site (util.normalize, util.seasons.read_events, the admin pickers) skips
flagged records, so it vanishes from every board but stays on disk and can be
restored from the admin Remove page.

Records are addressed by ``(data file basename, line index)``. Data files are
append-only and edits rewrite a line in place, so a line index stays stable.
"""
from __future__ import annotations

import datetime
import os
from typing import List, Optional

import util.auth
import util.data
import util.seasons

_REMOVAL_FIELDS = ('removed', 'removed_by', 'removed_at')


def _files_by_name() -> dict:
    """``{basename: (path, mode)}`` for every data file in play."""
    return {
        os.path.basename(path): (path, mode)
        for path, mode in util.seasons.data_files().items()
    }


def _label(record: dict, mode: str) -> str:
    date = record.get('date')
    date_str = date.isoformat() if hasattr(date, 'isoformat') else (date or '?')
    store = record.get('store') or '?'
    if mode == 'events':
        standings = record.get('standings') or []
        earners = sum(1 for s in standings if s.get('earned_badge'))
        label = f'{date_str} — {store} — {len(standings)} standing(s), {earners} badge(s)'
    else:
        trainer = record.get('trainer') or '?'
        label = f'{date_str} — {store} — badge: {trainer}'
    author = record.get('author')
    if author:
        label += f' — by {author}'
    return label


def list_records(removed: bool) -> List[dict]:
    """Every record across all data files, newest first, filtered to
    ``removed`` (True: only soft-deleted ones, False: only live ones).

    Each entry is ``{'key', 'label', 'file', 'mode', 'record'}`` where ``key``
    is the ``"<file>:<line>"`` handle :func:`set_removed` takes.
    """
    out = []
    for name, (path, mode) in _files_by_name().items():
        for record in util.data.read_data_from_file(path):
            if util.data.is_removed(record) != removed:
                continue
            out.append({
                'key': f"{name}:{record['_line']}",
                'label': _label(record, mode),
                'file': name,
                'mode': mode,
                'record': record,
            })
    out.sort(
        key=lambda e: (e['record'].get('date') or datetime.date.min, e['record'].get('_line', 0)),
        reverse=True,
    )
    return out


def _resolve(key: str):
    """Map a ``"<file>:<line>"`` key to ``(path, record)``, or ``(None, None)``."""
    try:
        name, line = (key or '').rsplit(':', 1)
        line = int(line)
    except ValueError:
        return None, None
    entry = _files_by_name().get(name)
    if entry is None:  # only files the app knows about -- never an arbitrary path
        return None, None
    path, _ = entry
    record = next(
        (r for r in util.data.read_data_from_file(path) if r.get('_line') == line),
        None,
    )
    return (path, record) if record is not None else (None, None)


def set_removed(key: str, removed: bool) -> Optional[dict]:
    """Mark the record at ``key`` removed (or restore it). Returns the record
    as written, or None if the key doesn't resolve.
    """
    path, record = _resolve(key)
    if record is None:
        return None
    record = {k: v for k, v in record.items() if k not in _REMOVAL_FIELDS}
    if removed:
        record['removed'] = True
        record['removed_by'] = util.auth.current_username()
        record['removed_at'] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')
    date = record.get('date')
    if isinstance(date, datetime.date):
        record['date'] = date.isoformat()
    util.data.update_data_in_file(filename=path, line_index=record['_line'], contents=record)
    return record
