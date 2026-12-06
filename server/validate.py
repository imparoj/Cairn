"""Shape checks for stored items.

The browser renders a few item fields without escaping them (a tier number, a threshold, a type's colour and
abbreviation) and puts ids into attributes. The server therefore refuses any value that is not what the field
is meant to hold, whoever sends it: /api/sync, the public API and /api/import all come through here.

Python standard library only.
"""
import math
import re

ID_PATTERN = re.compile(r'^[A-Za-z0-9_.:-]{1,80}$')
FREE_ID_COLLECTIONS = ('types', 'reltypes')  # built-in model ids are names such as "Business Term"
COLOR = re.compile(r'^#(?:[0-9A-Fa-f]{3,4}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$')
ABBR = re.compile(r'^[A-Za-z0-9]{1,3}$')
DAY = re.compile(r'^\d{4}-\d{2}-\d{2}$')
SEVERITIES = ('Critical', 'High', 'Medium', 'Low')
ID_MESSAGE = 'Item ids may only use letters, numbers and _ . : - and be at most 80 characters'


def is_num(v):
    """A real, finite number (booleans and NaN do not count)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _num_or_none(v):
    return v is None or is_num(v)


class Invalid(ValueError):
    """A value that is not what its field holds. `field` names the item's field, so an import can drop just that value."""

    def __init__(self, msg, field=None):
        super().__init__(msg)
        self.field = field


def _bad(msg, field=None):
    raise Invalid(msg, field)


def valid_id(i):
    return isinstance(i, str) and bool(ID_PATTERN.match(i))


def check_item(coll, item, old=None):
    """Raise Invalid (a ValueError with a message fit for people) if a field that the app renders is not what it should be.
    On an update only the fields that changed are checked (`old` is the stored item), so an item that arrived with an odd legacy
    value can still be edited in other ways."""
    if not isinstance(item, dict):
        _bad('Items must be objects')
    old = old if isinstance(old, dict) else {}
    chg = lambda k: item.get(k) != old.get(k)
    if coll == 'assets':
        if chg('tier') and item.get('tier') is not None and (type(item['tier']) is not int or item['tier'] not in (1, 2, 3, 4)):
            _bad('An asset’s criticality tier must be 1, 2, 3 or 4, or empty', 'tier')
        cls = item.get('classifications')
        if chg('classifications') and cls is not None and not (isinstance(cls, list) and all(isinstance(x, str) and len(x) <= 80 for x in cls)):
            _bad('Classifications must be a list of names', 'classifications')
        c = item.get('contract')
        if chg('contract') and c is not None:
            if not isinstance(c, dict):
                _bad('A data contract must be an object', 'contract')
            for k in ('freshnessHours', 'minQuality'):
                if not _num_or_none(c.get(k)):
                    _bad(f'The contract’s {k} must be a number', 'contract')
            if c.get('since') is not None and not (isinstance(c['since'], str) and DAY.match(c['since'])):
                _bad('The contract’s start date must look like 2026-01-31', 'contract')
            rc = c.get('requiredColumns')
            if rc is not None and not (isinstance(rc, list) and all(isinstance(x, str) for x in rc)):
                _bad('The contract’s guaranteed columns must be a list of ids', 'contract')
        cert = item.get('certified')
        if chg('certified') and cert is not None and not (isinstance(cert, dict) and isinstance(cert.get('by'), str) and isinstance(cert.get('at'), str)):
            _bad('Certification must record who certified and when', 'certified')
        if chg('version') and not _num_or_none(item.get('version')):
            _bad('version must be a number', 'version')
        if chg('attrs') and item.get('attrs') is not None and not isinstance(item['attrs'], dict):
            _bad('Attributes must be an object', 'attrs')
    elif coll == 'rules':
        if chg('threshold'):
            if not is_num(item.get('threshold')) and item.get('threshold') is not None:
                _bad('A rule’s threshold must be a number', 'threshold')
            if is_num(item.get('threshold')) and not 0 <= item['threshold'] <= 100:
                _bad('A rule’s threshold must be between 0 and 100', 'threshold')
        res = item.get('results')
        if chg('results') and res is not None:
            if not isinstance(res, list):
                _bad('A rule’s results must be a list', 'results')
            for r in res:
                if not isinstance(r, dict) or not _num_or_none(r.get('pass')) or not _num_or_none(r.get('rows')) or not _num_or_none(r.get('failed')):
                    _bad('A rule’s results must hold numbers', 'results')
        chk = item.get('check')
        if chg('check') and chk is not None and not isinstance(chk, dict):
            _bad('A rule’s check must be an object', 'check')
    elif coll == 'types':
        if chg('color') and item.get('color') is not None and not (isinstance(item['color'], str) and COLOR.match(item['color'])):
            _bad('A type’s colour must look like #1a2b3c', 'color')
        if chg('abbr') and item.get('abbr') is not None and not (isinstance(item['abbr'], str) and ABBR.match(item['abbr'])):
            _bad('A type’s abbreviation must be one to three letters or numbers', 'abbr')
    elif coll == 'kpis':
        if chg('target') and not _num_or_none(item.get('target')):
            _bad('A KPI target must be a number', 'target')
    elif coll == 'tasks':
        if chg('severity') and item.get('severity') is not None and item['severity'] not in SEVERITIES:
            _bad('An incident’s severity must be Critical, High, Medium or Low', 'severity')
    elif coll == 'snapshots':
        if not (isinstance(item.get('date'), str) and DAY.match(item['date'])):
            _bad('A snapshot needs a date')
        vals = item.get('values')
        if vals is not None and not (isinstance(vals, dict) and len(vals) <= 60 and all(_num_or_none(v) for v in vals.values())):
            _bad('A snapshot’s values must be numbers', 'values')


def check_workspace(ws, clean=False):
    """Validate a whole workspace document (import or first load). Raises ValueError for what can't be repaired (the shape of the
    file, an item id). With clean=True a bad field value inside an item (an old export may hold odd ones) is dropped instead and
    reported: the return value is the list of what was dropped, in words."""
    from store import COLLECTIONS
    if not isinstance(ws, dict):
        _bad('That is not a Cairn workspace')
    dropped = []
    for coll in COLLECTIONS:
        val = ws.get(coll)
        if val is None:
            continue
        if coll == 'views':
            if not isinstance(val, dict) or not all(valid_id(k) and isinstance(v, list) for k, v in val.items()):
                _bad('The recently-viewed lists are not valid')
            continue
        if not isinstance(val, list) or not all(isinstance(x, dict) for x in val):
            _bad(f'“{coll}” must be a list of items')
        for x in val:
            if x.get('id') is None:
                if coll == 'snapshots' and x.get('date'):
                    pass
                else:
                    continue  # replace_workspace drops items without an id
            ident = x.get('id') if x.get('id') is not None else x.get('date')
            if coll not in FREE_ID_COLLECTIONS and not valid_id(ident):
                _bad(f'{ID_MESSAGE} (found “{str(ident)[:40]}” in {coll})')
            for _ in range(12):
                try:
                    check_item(coll, x)
                    break
                except Invalid as e:
                    if not clean or not e.field or e.field not in x:
                        raise
                    del x[e.field]
                    dropped.append(f'Left out the {e.field} of {coll[:-1] if coll.endswith("s") else coll} “{str(x.get("name") or ident)[:40]}”: {e}')
    return dropped
