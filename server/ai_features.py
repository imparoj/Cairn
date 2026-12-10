"""Cairn AI features: turning model answers into suggestions.

Four features (labels, description drafts, business term links, quality rule ideas) share one prompt builder and one answer reader per
feature. A person asking for one asset (`suggest_one`) and a bulk run (`ai_jobs`, through `plan_bulk` and `build_requests`) both use them, so
the evals test what production runs. The model never writes to the catalog: `apply_output` only creates suggestions, and only after every
value has been checked against an allowlist. An item that fails a check is dropped and counted, never repaired into something the model did
not say.

Python standard library only. Every model call goes through `ai.py`.
"""
import json
import math
import re
import threading
from dataclasses import dataclass

import ai
import suggestions
from store import ROLES

CLASSIFY_LABELS = ('PII', 'Sensitive', 'Confidential', 'Financial')  # never 'Public': it reads as "safe to share" (P1-D9)
CLASSIFY_CHUNK = 50  # columns per request
CLASSIFY_MIN_CONFIDENCE = 0.6
CLASSIFY_MAX_LABELS = 2  # per column per answer

DESCRIBE_TYPES = ('Table', 'Column')
DESCRIBE_MAX_CHARS = 1000
DESCRIBE_MIN_CONFIDENCE = 0.5
PLACEHOLDER = re.compile(r'^(?:(?:Table|View) harvested from .+|Harvested from the .+ connection)\.$')  # sources.scan's own placeholder text
SAMPLE_ECHO_MIN = 4  # a sample value this short is not treated as an echo

GLOSSARY_TYPES = ('Table', 'Column', 'Report')
GLOSSARY_MAX_TERMS = 300  # candidate terms sent with every request
GLOSSARY_PREFILTER = 60  # above GLOSSARY_MAX_TERMS terms: the 60 best by lexical score, per asset
GLOSSARY_MAX_LINKS = 2
GLOSSARY_MIN_CONFIDENCE = 0.6

RULE_KINDS = ('not_null', 'unique', 'regex', 'range', 'allowed', 'freshness', 'row_count')  # never 'sql'
RULES_MAX = 3
RULES_MIN_CONFIDENCE = 0.5

TEXT_CARD_DESC, TEXT_CARD_NAME, TEXT_CARD_ATTR, TERM_DESC = 400, 120, 200, 300
RATIONALE_CAP = 300
CONTROL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')

SUGGEST_TYPES = {'classify': ('Table', 'Column'), 'describe': DESCRIBE_TYPES, 'glossary': GLOSSARY_TYPES, 'rules': ('Table', 'Column')}
FIELD_OF = {'classify': 'classifications', 'describe': 'description', 'glossary': 'represents', 'rules': 'rule'}
FEATURE_NOUN = {'classify': 'Data class suggestions', 'describe': 'Description drafts', 'glossary': 'Business term suggestions', 'rules': 'Quality rule ideas'}

SYSTEMS = {
    'classify': '''You label columns in a data catalog with sensitivity classes so stewards can review them.
Classes:
- PII: identifies or describes a specific person: names, email addresses, phone numbers, postal addresses, birth dates,
  government or account numbers tied to a person, device or online identifiers, precise location.
- Sensitive: would cause harm if exposed: health, biometrics, payment card or bank account numbers, passwords or secrets,
  racial or ethnic origin, religion, sexual orientation, criminal records, individual pay.
- Confidential: internal business information not meant for outsiders: pricing terms, margins, contracts, unreleased plans.
- Financial: money amounts and financial measures: revenue, cost, price, balance, payment amount.
A column can have several classes or none. Decide from the column's name, data type, description, its table, and the profile
figures. A vague name alone is not enough; prefer no class to a weak guess. For each column give a confidence from 0 to 1 and one
sentence (under 30 words) naming the metadata that led you there. Answer once for every column listed, using its ref.''',
    'describe': '''You draft descriptions for tables and columns in a data catalog. A steward will review your draft before anyone sees it.
Write one to three plain sentences, at most 60 words, no markdown. Say what one row (for a table) or one value (for a column)
represents and what it is used for, using only what the metadata shows: names, types, the table it belongs to, related assets
and linked business terms. Do not invent owners, systems, business rules, figures or history. Do not quote sample values.
If the metadata is too thin to say anything useful, set insufficient to true and leave description empty.''',
    'glossary': '''You link data assets to the business glossary terms they represent. A link means the asset holds data that the term defines:
for example a customer_id column represents the term Customer, and an orders table represents Order. Choose at most two terms
from the candidate list, by ref, and only when the asset's name, description or table make the link clear. An empty list is a
good answer when nothing fits. For each link give a confidence from 0 to 1 and one sentence (under 30 words) explaining it.''',
    'rules': '''You propose data quality checks for one column or table in a data catalog. A steward reviews each one before it is added,
and checks only run when someone runs them. Allowed kinds:
- not_null: the column is always filled.  - unique: no value repeats.
- regex: values match a simple regular expression (no nested repeats such as (a+)+; at most 200 characters).
- range: values lie between min and max; each bound is a number, a date like 2020-01-31, or today, today-7d, today+1y.
- allowed: values come from a short list (at most 50 items, no commas inside an item).
- freshness: the newest load is at most N hours old.   - row_count: the table has at least N rows (tables only).
Columns can use every kind except row_count. Tables can use only row_count and freshness.
Use the profile: a distinct share of 100% suggests unique, a null share of 0% suggests not_null. Do not repeat a check the
asset already has. Propose at most three, each with a short name, a quality dimension, a pass threshold between 90 and 100,
a confidence from 0 to 1 and a one-sentence reason. Never write SQL. Fields that do not apply to a kind must be null.''',
}

_NUM = {'type': 'number'}
_STR = {'type': 'string'}
_NULL = {'type': 'null'}
SCHEMAS = {
    'classify': {'type': 'object', 'additionalProperties': False, 'required': ['columns'],
                 'properties': {'columns': {'type': 'array', 'items': {
                     'type': 'object', 'additionalProperties': False, 'required': ['ref', 'labels', 'confidence', 'rationale'],
                     'properties': {'ref': _STR, 'labels': {'type': 'array', 'items': {'type': 'string', 'enum': list(CLASSIFY_LABELS)}},
                                    'confidence': _NUM, 'rationale': _STR}}}}},
    'describe': {'type': 'object', 'additionalProperties': False, 'required': ['description', 'insufficient', 'confidence', 'rationale'],
                 'properties': {'description': _STR, 'insufficient': {'type': 'boolean'}, 'confidence': _NUM, 'rationale': _STR}},
    'glossary': {'type': 'object', 'additionalProperties': False, 'required': ['links'],
                 'properties': {'links': {'type': 'array', 'items': {
                     'type': 'object', 'additionalProperties': False, 'required': ['term_ref', 'confidence', 'rationale'],
                     'properties': {'term_ref': _STR, 'confidence': _NUM, 'rationale': _STR}}}}},
    'rules': {'type': 'object', 'additionalProperties': False, 'required': ['rules'],
              'properties': {'rules': {'type': 'array', 'items': {
                  'type': 'object', 'additionalProperties': False,
                  'required': ['name', 'dimension', 'threshold', 'kind', 'pattern', 'min', 'max', 'values', 'hours', 'column', 'min_rows', 'confidence', 'rationale'],
                  'properties': {
                      'name': _STR,
                      'dimension': {'type': 'string', 'enum': list(suggestions.DIMENSIONS)},
                      'threshold': _NUM,
                      'kind': {'type': 'string', 'enum': list(RULE_KINDS)},
                      'pattern': {'anyOf': [_STR, _NULL]},
                      'min': {'anyOf': [_STR, _NUM, _NULL]},
                      'max': {'anyOf': [_STR, _NUM, _NULL]},
                      'values': {'anyOf': [{'type': 'array', 'items': _STR}, _NULL]},
                      'hours': {'anyOf': [_NUM, _NULL]},
                      'column': {'anyOf': [_STR, _NULL]},
                      'min_rows': {'anyOf': [_NUM, _NULL]},
                      'confidence': _NUM, 'rationale': _STR}}}}},
}

_INFLIGHT = set()
_INFLIGHT_LOCK = threading.Lock()


@dataclass
class Req:
    prepared: ai.Prepared
    refs: dict  # ref -> asset id (or term id for glossary 't…' refs)
    asset_ids: list  # assets this request is about (recorded in ai_calls.asset_ids)
    system: str = ''  # the feature's system prompt and shared context, kept so a foreground call can pass them to ai.complete
    cached_context: str = None


# ------------------------------------------------------------------ the catalog, read once
class Cat:
    """One read of what prompts and planning need, with the lookups they use."""

    def __init__(self, store, ws=None):
        with store.db() as c:
            self.assets = {a['id']: a for a in store.load_items(c, 'assets')}
            self.relations = store.load_items(c, 'relations')
            self.types = store.load_items(c, 'types')
            self.rules = store.load_items(c, 'rules')
            self.domains = {d['id']: d for d in store.load_items(c, 'domains')}
        self.ws = {'assets': self.assets, 'relations': self.relations, 'types': self.types, 'rules': self.rules}
        self.contains, self.parent, self.up, self.down, self.represents = {}, {}, {}, {}, {}
        for r in self.relations:
            t, s, d = r.get('type'), r.get('source'), r.get('target')
            if t == 'contains':
                self.contains.setdefault(s, []).append(d)
                self.parent[d] = s
            elif t == 'feeds':
                self.down.setdefault(s, []).append(d)
                self.up.setdefault(d, []).append(s)
            elif t == 'represents':
                self.represents.setdefault(s, []).append(d)
        self.business = suggestions._business_types(self.types)

    def name(self, aid):
        return (self.assets.get(aid) or {}).get('name')

    def domain_name(self, a):
        return (self.domains.get(a.get('domainId')) or {}).get('name')

    def card(self, a, ref=None):
        """asset_card plus the length limits of the spec. The id is left out: the model refers to assets by ref."""
        p = self.assets.get(self.parent.get(a['id']))
        card = ai.asset_card(a, self.domain_name(a), p.get('name') if p else None)
        card.pop('id', None)
        card['name'] = str(card.get('name') or '')[:TEXT_CARD_NAME]
        card['description'] = str(card.get('description') or '')[:TEXT_CARD_DESC]
        card['parent'] = str(card['parent'])[:TEXT_CARD_NAME] if card.get('parent') else None
        card['attrs'] = {str(k)[:60]: (str(v)[:TEXT_CARD_ATTR] if isinstance(v, str) else v) for k, v in list(card.get('attrs', {}).items())[:30]}
        return dict({'ref': ref}, **card) if ref else card

    def samples(self, a, eff):
        """(values or None). Only the two features allowed to send samples call this, and only when the admin allows it for this asset."""
        vals, why = ai.sample_values(a, (a.get('live') or {}).get('samples') or [], egress=eff['egress'], assets=self.assets, contains=self.contains)
        return vals if why == 'ok' else None


def _wrap(obj, label):
    return ai.wrap_untrusted(json.dumps(obj, ensure_ascii=False), label)


def needs_description(a):
    d = (a.get('description') or '').strip()
    return not d or bool(PLACEHOLDER.match(d))


def _clean_text(v, cap=RATIONALE_CAP):
    if not isinstance(v, str):
        return ''
    return re.sub(r'\s+', ' ', CONTROL.sub('', v)).strip()[:cap]


def _conf(v):
    """A confidence clamped to 0..1, or None when it isn't a finite number."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return max(0.0, min(1.0, float(v)))


# ------------------------------------------------------------------ glossary matching
_STOP = {'id', 'key', 'code', 'the', 'of'}


def tokens(name):
    """Lowercase words of a name: split on non-letters and camelCase, minus filler words, with a trailing 's' stripped."""
    out = set()
    for w in re.split(r'[^A-Za-z]+', re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', name or '')):
        w = w.lower()
        if not w or w in _STOP:
            continue
        out.add(w[:-1] if w.endswith('s') and len(w) > 2 else w)
    return out


def lexical_score(asset, term, parent_name=None):
    """Jaccard of the words in the asset's name (and its table's) and the term's name. The offline baseline for the glossary eval."""
    a = tokens((asset.get('name') or '') + ' ' + (parent_name or ''))
    b = tokens(term.get('name') or '')
    return len(a & b) / len(a | b) if a | b else 0.0


# ------------------------------------------------------------------ building requests
def _prep(store, feature, system, content, eff, batch, cached=None, samples=False):
    return ai.prepare(store, feature=feature, system=system, messages=[{'role': 'user', 'content': content}], cached_context=cached,
                      output_schema=SCHEMAS[feature], samples_included=samples, batch=batch, eff=eff)


def _classify_requests(store, cat, ids, eff, batch, skipped):
    groups = {}
    for aid in sorted(ids, key=lambda i: cat.name(i) or ''):
        groups.setdefault(cat.parent.get(aid) or '', []).append(aid)
    out = []
    for pid, cols in groups.items():
        for i in range(0, len(cols), CLASSIFY_CHUNK):
            chunk = cols[i:i + CLASSIFY_CHUNK]
            refs = {f'c{n}': aid for n, aid in enumerate(chunk, 1)}
            items = []
            for ref, aid in refs.items():
                card = cat.card(cat.assets[aid], ref)
                a = cat.assets[aid]
                items.append({'ref': ref, 'name': card['name'], 'type': (a.get('attrs') or {}).get('Data type'), 'description': card['description'],
                              'attrs': card['attrs'], 'classifications': card['classifications'], 'profile': card.get('profile')})
            table = cat.card(cat.assets[pid]) if pid in cat.assets else {}
            content = f'Table:\n{_wrap(table, "table")}\nColumns to classify:\n{_wrap(items, "columns")}'
            try:
                prep = _prep(store, 'classify', SYSTEMS['classify'], content, eff, batch)  # never samples (P1-D6)
            except ai.TooLarge:
                skipped['too_large'] = skipped.get('too_large', 0) + len(chunk)
                continue
            out.append(Req(prep, refs, list(chunk), SYSTEMS['classify']))
    return out


def _describe_requests(store, cat, ids, eff, batch, skipped):
    out = []
    for aid in ids:
        a = cat.assets[aid]
        parts = [('Asset to describe', 'asset', cat.card(a))]
        p = cat.assets.get(cat.parent.get(aid))
        if p:
            parts.append(('The table it belongs to', 'parent', cat.card(p)))
        if a.get('type') == 'Table':
            kids = [cat.assets[k] for k in cat.contains.get(aid, []) if k in cat.assets][:60]
            parts.append(('Its columns', 'columns', [{'name': str(k.get('name'))[:TEXT_CARD_NAME], 'type': (k.get('attrs') or {}).get('Data type'),
                                                      'description': str(k.get('description') or '')[:TEXT_CARD_DESC]} for k in kids]))
        for label, key, rel in (('Feeds this asset', 'upstream', cat.up), ('Fed by this asset', 'downstream', cat.down)):
            names = [str(cat.name(x))[:TEXT_CARD_NAME] for x in rel.get(aid, []) if cat.name(x)][:10]
            if names:
                parts.append((label, key, names))
        terms = [cat.assets[t] for t in cat.represents.get(aid, []) if t in cat.assets][:3]
        if terms:
            parts.append(('Business terms it represents', 'terms', [{'name': str(t.get('name'))[:TEXT_CARD_NAME], 'description': str(t.get('description') or '')[:TERM_DESC]} for t in terms]))
        vals = cat.samples(a, eff)
        if vals:
            parts.append(('A few sample values', 'samples', vals))
        content = '\n'.join(f'{label}:\n{_wrap(obj, key)}' for label, key, obj in parts)
        try:
            prep = _prep(store, 'describe', SYSTEMS['describe'], content, eff, batch, samples=bool(vals))
        except ai.TooLarge:
            skipped['too_large'] = skipped.get('too_large', 0) + 1
            continue
        out.append(Req(prep, {'a': aid}, [aid], SYSTEMS['describe']))
    return out


def glossary_terms(cat):
    """Every business term, sorted by name, as (ref, asset) pairs: t1, t2..."""
    terms = sorted((a for a in cat.assets.values() if a.get('type') in cat.business), key=lambda a: (a.get('name') or '', a['id']))
    return [(f't{n}', a) for n, a in enumerate(terms, 1)]


def _term_item(ref, t):
    return {'ref': ref, 'name': str(t.get('name') or '')[:TEXT_CARD_NAME], 'type': t.get('type'), 'description': str(t.get('description') or '')[:TERM_DESC]}


def _glossary_requests(store, cat, ids, eff, batch, skipped):
    terms = glossary_terms(cat)
    shared = len(terms) <= GLOSSARY_MAX_TERMS
    cached = 'Candidate terms:\n' + _wrap([_term_item(r, t) for r, t in terms], 'terms') if shared and terms else None
    out = []
    for aid in ids:
        a = cat.assets[aid]
        refs, extra = {'a': aid}, ''
        if shared:
            refs.update({r: t['id'] for r, t in terms})
        else:  # too many terms for every request: this asset's best matches, in the user message, with no shared cache
            pname = cat.name(cat.parent.get(aid))
            mine = [(r, t) for r, t in terms if t['id'] != aid and t['id'] not in cat.represents.get(aid, [])]
            mine = sorted(mine, key=lambda rt: -lexical_score(a, rt[1], pname))[:GLOSSARY_PREFILTER]
            refs.update({r: t['id'] for r, t in mine})
            extra = 'Candidate terms:\n' + _wrap([_term_item(r, t) for r, t in mine], 'terms') + '\n'
        parts = [('Asset', 'asset', cat.card(a))]
        p = cat.assets.get(cat.parent.get(aid))
        if p:
            parts.append(('The table it belongs to', 'parent', cat.card(p)))
        content = extra + '\n'.join(f'{label}:\n{_wrap(obj, key)}' for label, key, obj in parts)
        try:
            prep = _prep(store, 'glossary', SYSTEMS['glossary'], content, eff, batch, cached=cached)
        except ai.TooLarge:
            skipped['too_large'] = skipped.get('too_large', 0) + 1
            continue
        out.append(Req(prep, refs, [aid], SYSTEMS['glossary'], cached))
    return out


def _rules_requests(store, cat, ids, eff, batch, skipped):
    out = []
    for aid in ids:
        a = cat.assets[aid]
        parts = [('Asset', 'asset', cat.card(a))]
        p = cat.assets.get(cat.parent.get(aid))
        if p:
            parts.append(('The table it belongs to', 'parent', cat.card(p)))
        parts.append(('Checks it already has', 'existing_rules', [{'name': str(r.get('name'))[:TEXT_CARD_NAME], 'kind': (r.get('check') or {}).get('kind')}
                                                                  for r in cat.rules if r.get('assetId') == aid]))
        if a.get('type') == 'Table':
            kids = [cat.assets[k] for k in cat.contains.get(aid, []) if k in cat.assets][:60]
            parts.append(('Its columns', 'columns', [{'name': ((k.get('source') or {}).get('column') or str(k.get('name')))[:TEXT_CARD_NAME],
                                                      'type': (k.get('attrs') or {}).get('Data type')} for k in kids]))
        vals = cat.samples(a, eff)
        if vals:
            parts.append(('A few sample values', 'samples', vals))
        content = '\n'.join(f'{label}:\n{_wrap(obj, key)}' for label, key, obj in parts)
        try:
            prep = _prep(store, 'rules', SYSTEMS['rules'], content, eff, batch, samples=bool(vals))
        except ai.TooLarge:
            skipped['too_large'] = skipped.get('too_large', 0) + 1
            continue
        out.append(Req(prep, {'a': aid}, [aid], SYSTEMS['rules']))
    return out


_BUILDERS = {'classify': _classify_requests, 'describe': _describe_requests, 'glossary': _glossary_requests, 'rules': _rules_requests}


def build_requests(store, feature, asset_ids, eff, *, batch, ws=None, skipped=None, cat=None):
    """The requests for these assets: one for each asset, except labels, which go in chunks of CLASSIFY_CHUNK columns per table."""
    if feature not in _BUILDERS:
        raise ValueError(f'Unknown AI feature “{feature}”')
    cat = cat or Cat(store, ws)
    ids = [i for i in dict.fromkeys(asset_ids) if i in cat.assets]
    return _BUILDERS[feature](store, cat, ids, eff, batch, skipped if skipped is not None else {})


# ------------------------------------------------------------------ reading answers
def _current_asset(store, c, aid):
    if c is not None:
        return (store.item_revs(c, 'assets', [aid]).get(aid) or (0, None, None))[1]
    with store.db() as c2:
        return (store.item_revs(c2, 'assets', [aid]).get(aid) or (0, None, None))[1]


def _echoes_samples(text, asset):
    return any(isinstance(v, (str, int, float)) and len(str(v)) >= SAMPLE_ECHO_MIN and str(v) in text for v in ((asset or {}).get('live') or {}).get('samples') or [])


def _rule_proposal(item):
    """The stored proposal shape (suggestions._validate checks it) from one flat answer item."""
    kind = item.get('kind')
    chk = {'kind': kind}
    if kind == 'regex':
        chk['pattern'] = item.get('pattern')
    elif kind == 'range':
        chk.update(min=item.get('min'), max=item.get('max'))
    elif kind == 'allowed':
        chk['values'] = item.get('values')
    elif kind == 'freshness':
        chk.update(hours=item.get('hours'), column=item.get('column'))
    elif kind == 'row_count':
        chk['min_rows'] = item.get('min_rows')
    elif kind == 'sql':
        chk['sql'] = item.get('sql')  # not in the schema: left in so _validate refuses it by name
    return {'name': item.get('name'), 'dimension': item.get('dimension'), 'threshold': item.get('threshold'), 'check': chk}


def apply_output(store, feature, data, refs, asset_ids, *, model, call_id, created_by, c=None, ws=None, sink=None):
    """Turn a parsed answer into suggestions. Returns (made, invalid). With `sink` (a list) nothing is written: the would-be suggestions
    are appended to it, with skipped and invalid items marked, so the evals can score exactly what production would store."""
    state = {'made': 0, 'invalid': 0, 'ws': ws}

    def bad(why, **kw):
        state['invalid'] += 1
        if sink is not None:
            sink.append(dict({'invalid': why}, **kw))

    def skip(why, aid):
        if sink is not None:
            sink.append({'assetId': aid, 'skipped': why})

    def emit(aid, field, proposed, rationale, conf):
        try:
            if sink is not None:
                if state['ws'] is None:
                    state['ws'] = Cat(store).ws
                a = state['ws']['assets'].get(aid)
                if a is None:
                    raise ValueError('No asset with that id')
                value = suggestions._validate(field, proposed, a, state['ws'])
                if suggestions._already_so(field, a, value, state['ws']):
                    return
                sink.append({'assetId': aid, 'field': field, 'proposed': value, 'confidence': conf, 'rationale': rationale})
                state['made'] += 1
                return
            v = suggestions.create(store, feature=feature, asset_id=aid, field=field, proposed=proposed, rationale=rationale, confidence=conf,
                                   model=model, call_id=call_id, created_by=created_by, c=c, ws=ws)
        except ValueError:
            bad('rejected by validation', assetId=aid)
            return
        if v is not None:
            state['made'] += 1

    items = None
    key = {'classify': 'columns', 'glossary': 'links', 'rules': 'rules'}.get(feature)
    if feature == 'describe':
        items = [data] if isinstance(data, dict) else None
    elif isinstance(data, dict) and isinstance(data.get(key), list):
        items = data[key]
    if items is None:
        bad('answer has the wrong shape')
        return state['made'], state['invalid']
    aid0 = refs.get('a')
    if feature == 'classify':
        seen = set()
        for it in items:
            ref = it.get('ref') if isinstance(it, dict) else None
            if not isinstance(ref, str) or ref not in refs or ref in seen:
                bad('unknown or repeated ref', ref=str(ref)[:20])
                continue
            seen.add(ref)
            aid = refs[ref]
            conf, labels = _conf(it.get('confidence')), it.get('labels')
            if conf is None or not isinstance(labels, list) or not all(isinstance(x, str) for x in labels):
                bad('malformed item', assetId=aid)
                continue
            labels = list(dict.fromkeys(labels))
            if any(x not in CLASSIFY_LABELS for x in labels):  # checked before the limit: a Public (or unknown) label is invalid wherever it is
                bad('label outside the allowed list', assetId=aid)
                continue
            labels = labels[:CLASSIFY_MAX_LABELS]
            if not labels:
                skip('no_label', aid)
                continue
            if conf < CLASSIFY_MIN_CONFIDENCE:
                skip('low_confidence', aid)
                continue
            why = _clean_text(it.get('rationale'))
            for lab in labels:
                emit(aid, 'classifications', lab, why, conf)
    elif feature == 'describe':
        it = items[0]
        conf, desc = _conf(it.get('confidence')), it.get('description')
        if conf is None or not isinstance(desc, str) or not isinstance(it.get('insufficient'), bool):
            bad('malformed item', assetId=aid0)
        elif it['insufficient'] or not desc.strip():
            skip('insufficient', aid0)
        elif conf < DESCRIBE_MIN_CONFIDENCE:
            skip('low_confidence', aid0)
        else:
            text = CONTROL.sub('', desc.replace('\r\n', '\n')).strip()
            asset = _current_asset(store, c, aid0)
            low = text.lower()
            if len(text) > DESCRIBE_MAX_CHARS or '<catalog_data' in low or '</catalog' in low or PLACEHOLDER.match(text) or _echoes_samples(text, asset):
                bad('draft failed a check', assetId=aid0)
            else:
                emit(aid0, 'description', text, _clean_text(it.get('rationale')), conf)
    elif feature == 'glossary':
        seen = set()
        for it in items:
            ref = it.get('term_ref') if isinstance(it, dict) else None
            if not isinstance(ref, str) or ref == 'a' or ref not in refs or ref in seen or len(seen) >= GLOSSARY_MAX_LINKS:
                bad('unknown, repeated or surplus term', ref=str(ref)[:20])
                continue
            seen.add(ref)
            conf = _conf(it.get('confidence'))
            if conf is None:
                bad('malformed item', assetId=aid0)
            elif conf < GLOSSARY_MIN_CONFIDENCE:
                skip('low_confidence', aid0)
            else:
                emit(aid0, 'represents', refs[ref], _clean_text(it.get('rationale')), conf)
        if not items:
            skip('empty', aid0)
    elif feature == 'rules':
        for n, it in enumerate(items):
            conf = _conf(it.get('confidence')) if isinstance(it, dict) else None
            if conf is None or n >= RULES_MAX:
                bad('malformed or surplus rule', assetId=aid0)
            elif conf < RULES_MIN_CONFIDENCE:
                skip('low_confidence', aid0)
            else:
                emit(aid0, 'rule', _rule_proposal(it), _clean_text(it.get('rationale')), conf)
        if not items:
            skip('empty', aid0)
    return state['made'], state['invalid']


# ------------------------------------------------------------------ one asset, in the foreground
def _rank(acct):
    return ROLES.index(acct['role'])


def suggest_one(store, check, acct, asset_id, feature):
    """POST /api/ai/suggest: one synchronous call for one asset. Returns (status, body)."""
    if _rank(acct) < ROLES.index('editor'):
        return 403, {'error': 'Suggestions need the Editor role or higher.'}
    if feature not in SUGGEST_TYPES:
        return 400, {'error': 'feature must be one of: ' + ', '.join(SUGGEST_TYPES)}
    cat = Cat(store)
    a = cat.assets.get(asset_id)
    if a is None:
        return 404, {'error': 'No asset with that id'}
    if a.get('type') not in SUGGEST_TYPES[feature]:
        return 400, {'error': f'{ai.FEATURES[feature]["label"]} isn’t available for a {a.get("type")}.'}
    if feature == 'rules' and not (a.get('source') or {}).get('conn'):
        return 400, {'error': 'Rule ideas need an asset scanned from a connected source.'}
    key = (asset_id, feature)
    with _INFLIGHT_LOCK:
        if key in _INFLIGHT:
            return 409, {'error': 'Claude is already working on this asset.'}
        _INFLIGHT.add(key)
    try:
        eff = ai.effective(store)
        ids, note = [asset_id], None
        if feature == 'classify' and a.get('type') == 'Table':
            cols = sorted((k for k in cat.contains.get(asset_id, []) if (cat.assets.get(k) or {}).get('type') == 'Column'), key=lambda k: cat.name(k) or '')
            todo = [k for k in cols if not set(cat.assets[k].get('classifications') or []) & set(CLASSIFY_LABELS)]
            ids = todo[:CLASSIFY_CHUNK]
            if not ids:
                return 200, {'ok': False, 'outcome': 'nothing_to_do', 'note': 'Every column here already has a data class.'}
            if len(todo) > len(ids):
                note = f'Checked {len(ids)} of {len(todo)} columns. Use a bulk run for the rest.'
        skipped = {}
        reqs = build_requests(store, feature, ids, eff, batch=False, skipped=skipped, cat=cat)
        if not reqs:
            return 200, {'ok': False, 'outcome': 'too_large', 'note': 'That request is too large for the selected model.'}
        req = reqs[0]  # a foreground Suggest makes at most one model call
        p = req.prepared
        r = ai.complete(store, feature=feature, actor={'user_id': acct['user_id'], 'email': acct['email']}, system=req.system,
                        messages=p.params['messages'], cached_context=req.cached_context, output_schema=SCHEMAS[feature],
                        asset_ids=req.asset_ids, samples_included=p.samples_included)
        if not r.ok:
            return 200, {'ok': False, 'outcome': r.outcome, 'note': r.note}
        made, invalid = apply_output(store, feature, r.data, req.refs, req.asset_ids, model=r.model, call_id=r.call_id, created_by=acct['user_id'])
        with store.db() as c:
            rows = [dict(x) for x in c.execute("SELECT * FROM suggestions WHERE call_id=? AND status='pending' ORDER BY created_at, id", (r.call_id,))]
        created = suggestions.visible(store, check, acct, rows) if rows else []
        if not created:
            note = ' '.join(x for x in (note, 'Claude had nothing to add.') if x)
        return 200, {'ok': True, 'outcome': 'ok', 'model': r.model, 'costUsd': r.cost_usd, 'created': created, 'invalid': invalid, 'note': note}
    finally:
        with _INFLIGHT_LOCK:
            _INFLIGHT.discard(key)


def handle_suggest(store, check, acct, verb, data):
    """POST /api/ai/suggest {"assetId", "feature"}. Returns (status, body)."""
    if verb != 'POST':
        return 405, {'error': 'Use POST'}
    if _rank(acct) < ROLES.index('editor'):
        return 403, {'error': 'Suggestions need the Editor role or higher.'}
    if not isinstance(data, dict) or not isinstance(data.get('assetId'), str) or not isinstance(data.get('feature'), str):
        return 400, {'error': 'Send the assetId and the feature'}
    return suggest_one(store, check, acct, data['assetId'], data['feature'])


# ------------------------------------------------------------------ planning a bulk run
def plan_bulk(store, feature, scope, eff, cat=None):
    """{'requests': [Req], 'items': n, 'skipped': {...}} for a bulk run. Raises ValueError for a scope that doesn't make sense."""
    if feature not in ('classify', 'describe', 'glossary'):
        raise ValueError(f'“{feature}” can only be suggested one asset at a time')
    cat = cat or Cat(store)
    if not isinstance(scope, dict) or len(scope) > 1 or any(k not in ('domain', 'connection', 'assetIds') for k in scope):
        raise ValueError('Choose one scope: a domain, a source or a list of assets')
    pool = list(cat.assets.values())
    skipped = {'pending': 0, 'done': 0, 'type': 0}
    if 'domain' in scope:
        if not isinstance(scope['domain'], str) or scope['domain'] not in cat.domains:
            raise ValueError('That domain doesn’t exist')
        pool = [a for a in pool if a.get('domainId') == scope['domain']]
    elif 'connection' in scope:
        if not isinstance(scope['connection'], str) or store.connection(scope['connection']) is None:
            raise ValueError('That source doesn’t exist')
        pool = [a for a in pool if (a.get('source') or {}).get('conn') == scope['connection']]
    elif 'assetIds' in scope:
        ids = scope['assetIds']
        if not isinstance(ids, list) or not ids or len(ids) > 2000 or not all(isinstance(i, str) for i in ids):
            raise ValueError('assetIds must be a list of 1 to 2000 asset ids')
        missing = [i for i in ids if i not in cat.assets]
        if missing:
            raise ValueError('Some of those assets don’t exist')
        pool = [cat.assets[i] for i in dict.fromkeys(ids)]
    types = {'classify': ('Column',), 'describe': DESCRIBE_TYPES, 'glossary': GLOSSARY_TYPES}[feature]
    field = FIELD_OF[feature]
    with store.db() as c:
        pending = {r[0] for r in c.execute("SELECT asset_id FROM suggestions WHERE status='pending' AND field=?", (field,))}
    note, chosen = None, []
    if feature == 'glossary' and not any(a.get('type') in cat.business for a in cat.assets.values()):
        return {'requests': [], 'items': 0, 'skipped': skipped, 'note': 'There are no business terms to link to yet.'}
    for a in sorted(pool, key=lambda x: (x.get('name') or '', x['id'])):
        if a.get('type') not in types:
            skipped['type'] += 1
            continue
        if feature == 'classify':
            done = bool(set(a.get('classifications') or []) & set(CLASSIFY_LABELS))
        elif feature == 'describe':
            done = not needs_description(a)
        else:
            done = bool(cat.represents.get(a['id']))
        if done:
            skipped['done'] += 1
        elif a['id'] in pending:
            skipped['pending'] += 1
        else:
            chosen.append(a['id'])
    if len(chosen) > ai.max_items():
        return {'requests': [], 'items': len(chosen), 'skipped': skipped, 'note': note}  # the caller refuses it with the count
    reqs = build_requests(store, feature, chosen, eff, batch=True, skipped=skipped, cat=cat) if chosen else []
    return {'requests': reqs, 'items': len(chosen), 'skipped': skipped, 'note': note}
