"""Ask Cairn: answers questions such as "what breaks if I change X?" from the
catalog's own lineage, contracts, quality rules, tiers and ownership.

Every answer is computed from workspace facts first. If the Anthropic SDK is
installed and credentials are available, Claude rewrites the facts into a
plain-language answer; otherwise Cairn writes the answer itself. Either way the
facts (and links) come from the catalog, never from the model.
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone

MODEL = 'claude-opus-5-5'

INTENTS = [
    ('drop', r'\b(drop|delete|remove|retire|decommission|get rid of)\b'),
    ('rename', r'\brenam\w*\b'),
    ('type', r'\b(data ?type|change (the )?type|cast|precision|varchar|decimal|integer)\b'),
    ('deprecate', r'\bdeprecat\w*\b'),
    ('privacy', r'\b(pii|personal data|personal information|sensitive|privacy|gdpr|ccpa|confidential)\b'),
    ('tasks', r"(waiting (on|for) me|\bmy (tasks|approvals|work|queue|inbox|to-?dos?)\b|assigned to me|for me to (do|approve|review)|what do i (need|have) to|anything for me|what should i (do|look at))"),
    ('changes', r"(what changed|what.s changed|what.s new|recent(ly)? (changed|updated)|recent changes|changes? (this|last) (week|month)|what happened|anything new)"),
    ('upstream', r'\b(where does|come from|comes from|source of|sources of|upstream|derived from|fed by|origin)\b'),
    ('owner', r'\b(who owns|owner of|who is responsible|steward of|who maintains|contact for)\b'),
    ('quality', r'\b(quality|reliable|trust|failing|incident|healthy|health)\b'),
    ('find', r'^\s*(show( me)?|find|list|search( for)?|look up|where (is|are|can i find)|which|what)\b.*\b(tables?|columns?|terms?|reports?|dashboards?|kpis?|policies|polic(y|ies)|pipelines?|models?|assets?|datasets?|code sets?|databases?)\b|^\s*(show( me)?|find|search( for)?|look up)\b'),
    ('change', r'\b(change|modify|alter|update|edit|break|impact|affect|depend)\w*\b'),
]
LABEL = {'drop': 'Drop or delete', 'rename': 'Rename', 'type': 'Change data type', 'deprecate': 'Deprecate',
         'change': 'Change', 'upstream': 'Upstream sources', 'owner': 'Ownership', 'quality': 'Quality', 'privacy': 'Personal data',
         'tasks': 'Your tasks', 'changes': 'Recent changes', 'find': 'Search', 'help': 'Getting started'}
TYPE_WORDS = {'table': 'Table', 'column': 'Column', 'term': 'Business Term', 'report': 'Report', 'dashboard': 'Report', 'kpi': 'KPI',
              'policy': 'Policy', 'policie': 'Policy', 'pipeline': 'Pipeline', 'model': 'ML Model', 'code set': 'Code Set', 'database': 'Database'}
FOLLOW_UP = re.compile(r'\b(it|its|that|this|they|them|those|these|the same)\b', re.I)
HELP = ('Here are things you can ask:\n'
        '- **What breaks if I change** a table, column or term?\n'
        '- **Where does** a column or report **come from**?\n'
        '- **Who owns** an asset? **Is** it **reliable**?\n'
        '- **What\'s waiting for me?** or **What changed this week?**\n'
        '- **Show me** customer tables, revenue reports or PII columns\n'
        '- **Which personal data has no policy?** or **What is failing right now?**')
SENSITIVE = {'PII', 'Sensitive'}
LOOKS_SENSITIVE = re.compile(r'(^|[._])(email|full_name|first_name|last_name|birth|dob|phone|address|ssn|passport|iban|card_number)', re.I)


COMMAND = re.compile(r'^\s*(show( me)?|find|list|search( for)?|look up)\b', re.I)


def detect_intent(q):
    ql = q.lower()
    if COMMAND.match(ql) and not any(re.search(p, ql) for n, p in INTENTS if n in ('drop', 'rename', 'type', 'deprecate', 'upstream', 'owner', 'tasks', 'changes')):
        return 'find'  # "show me PII columns" is a search, even though it mentions personal data
    for name, pat in INTENTS:
        if re.search(pat, ql):
            return name
    return 'change'


class Graph:
    def __init__(self, ws):
        self.assets = {a['id']: a for a in ws['assets']}
        self.rels = ws['relations']
        self.users = {u['id']: u for u in ws['users']}
        self.rules = ws['rules']
        self.tasks = ws['tasks']
        self.products = ws.get('products', [])

    def out(self, i, t):
        return [r['target'] for r in self.rels if r['source'] == i and r['type'] == t]

    def inc(self, i, t):
        return [r['source'] for r in self.rels if r['target'] == i and r['type'] == t]

    def parent(self, i):
        p = self.inc(i, 'contains')
        return self.assets.get(p[0]) if p else None

    def walk(self, start, direction, depth=50):
        seen, frontier, level = set(start), list(start), {}
        for d in range(1, depth + 1):
            nxt = []
            for x in frontier:
                for y in (self.out(x, 'feeds') if direction == 'down' else self.inc(x, 'feeds')):
                    if y not in seen:
                        seen.add(y)
                        level[y] = d
                        nxt.append(y)
            frontier = nxt
            if not frontier:
                break
        return level

    def policies(self, i):
        direct = self.inc(i, 'governs')
        via_term = [p for t in self.out(i, 'represents') for p in self.inc(t, 'governs')]
        par = self.parent(i)
        via_parent = self.inc(par['id'], 'governs') if par else []
        return sorted(set(direct + via_term + via_parent))

    def sensitive(self, a):
        return bool(set(a.get('classifications') or []) & SENSITIVE)

    def edge(self, s, t):
        return next((r for r in self.rels if r['source'] == s and r['target'] == t and r['type'] == 'feeds'), None)

    def name(self, i):
        return (self.assets.get(i) or {}).get('name', i)

    def uname(self, u):
        return (self.users.get(u) or {}).get('name', u)


def resolve(g, question, asset_id, store, fuzzy=True):
    if asset_id and asset_id in g.assets:
        return [g.assets[asset_id]]
    ql = question.lower()
    hits = []
    for a in sorted(g.assets.values(), key=lambda a: -len(a['name'])):
        n = a['name'].lower()
        if len(n) >= 4 and re.search(r'(?<![\w.])' + re.escape(n) + r'(?![\w])', ql):
            if not any(n in h['name'].lower() for h in hits):
                hits.append(a)
    if hits:
        return hits[:3]
    words = set(re.findall(r'[a-z_][a-z0-9_]{2,}', ql))
    short = [a for a in g.assets.values() if a['type'] == 'Column' and a['name'].split('.')[-1].lower() in words and len(a['name'].split('.')[-1]) >= 4]
    if short:
        short.sort(key=lambda a: (a.get('tier') or 9, -len(g.walk([a['id']], 'down'))))
        return short[:1]
    if not fuzzy:
        return []
    found = store.search(re.sub(r'\b(what|which|who|where|does|break|breaks|if|i|we|change|the|a|an|to|of|in|is|it|happens|would|drop|rename)\b', ' ', ql), limit=3)
    return [g.assets[f['id']] for f in found if f['id'] in g.assets][:1]


def analyse(g, a, intent):
    aid = a['id']
    start = [aid]
    kids = []
    if a['type'] in ('Table', 'Database'):
        kids = [k for k in g.out(aid, 'contains')]
        if a['type'] == 'Database':
            kids += [c for t in kids for c in g.out(t, 'contains')]
    if intent == 'upstream':
        lvl = g.walk(start, 'up')
        items = sorted(lvl.items(), key=lambda kv: kv[1])
        return {'upstream': [{'id': i, 'hops': d, 'expr': (g.edge(i, aid) or {}).get('expr')} for i, d in items]}
    down = g.walk(start + kids, 'down')
    for k in kids:
        down.pop(k, None)
    # a column change also reaches the reports fed by the tables that hold the affected columns
    tables_hit = {(g.parent(i) or {}).get('id') for i in down if (g.assets.get(i) or {}).get('type') == 'Column'}
    tables_hit.discard(None)
    tables_hit.discard((g.parent(aid) or {}).get('id') if a['type'] == 'Column' else None)
    via_tables = g.walk(list(tables_hit), 'down')
    for i, d in via_tables.items():
        if (g.assets.get(i) or {}).get('type') == 'Report' and i not in down:
            down[i] = d + 1
    for t in tables_hit:
        down.setdefault(t, 1)
    down.pop(aid, None)
    impacted = [g.assets[i] for i in down if i in g.assets]
    ids = {x['id'] for x in impacted} | {aid}
    # contracts
    contracts = []
    for t in g.assets.values():
        c = t.get('contract')
        if not c:
            continue
        req = set(c.get('requiredColumns') or [])
        direct = aid in req or (a['type'] == 'Table' and t['id'] == aid) or bool(req & set(kids))
        downstream_req = req & ids
        if direct and intent in ('drop', 'rename', 'type'):
            contracts.append({'id': t['id'], 'effect': 'breach', 'why': 'a guaranteed column would change or disappear'})
        elif downstream_req or t['id'] in ids:
            contracts.append({'id': t['id'], 'effect': 'at risk', 'why': 'it depends on the changed data'})
    rules = [r for r in g.rules if r.get('assetId') in ids]
    terms = sorted({x for i in ids for x in g.out(i, 'represents')})
    products = [p for p in g.products if set(p.get('assets') or []) & ids]
    people = {}
    for x in impacted + [a]:
        for role, u in (('owner', x.get('owner')), ('steward', x.get('steward'))):
            if u:
                people.setdefault(u, set()).add(role)
    for x in impacted:
        for u in x.get('followers') or []:
            people.setdefault(u, set()).add('follower')
    incidents = [t for t in g.tasks if t.get('type') == 'Issue' and t.get('status') == 'Open' and t.get('assetId') in ids]
    crit = [x for x in impacted if x.get('tier') == 1]
    cert = [x for x in impacted if x.get('certified')]
    reports = [x for x in impacted if x['type'] == 'Report']
    breach = [c for c in contracts if c['effect'] == 'breach']
    risk = 'High' if (crit or cert or breach) else 'Medium' if impacted else 'Low'
    return {
        'risk': risk,
        'impacted': [{'id': x['id'], 'hops': down[x['id']], 'expr': None} for x in sorted(impacted, key=lambda x: (down[x['id']], x.get('tier') or 9, x['name']))],
        'counts': {'impacted': len(impacted), 'columns': sum(1 for x in impacted if x['type'] == 'Column'), 'tables': sum(1 for x in impacted if x['type'] == 'Table'),
                   'reports': len(reports), 'critical': len(crit), 'certified': len(cert)},
        'contracts': contracts, 'rules': [r['id'] for r in rules], 'terms': terms, 'products': [p['id'] for p in products],
        'people': [{'id': u, 'roles': sorted(r)} for u, r in sorted(people.items(), key=lambda kv: -len(kv[1]))],
        'incidents': [t['id'] for t in incidents],
    }


def privacy_facts(g, a):
    aid = a['id']
    kids = g.out(aid, 'contains') if a['type'] in ('Table', 'Database') else []
    if a['type'] == 'Database':
        kids += [c for t in kids for c in g.out(t, 'contains')]
    up = g.walk([aid] + kids, 'up')
    pool = {i for i in list(up) + kids + [aid] if (g.assets.get(i) or {}).get('type') == 'Column'}
    # a report or table also holds whatever flows into the tables that feed it
    for t in [i for i in up if (g.assets.get(i) or {}).get('type') == 'Table']:
        pool.update(c for c in g.out(t, 'contains') if (g.assets.get(c) or {}).get('type') == 'Column')
    cols = [g.assets[i] for i in pool if i in g.assets]
    classified = [c for c in cols if g.sensitive(c)]
    unclassified = [c for c in cols if not g.sensitive(c) and (LOOKS_SENSITIVE.search(c['name']) or (c.get('live') or {}).get('detected'))]
    ungoverned = [c for c in classified if not g.policies(c['id'])]
    down = g.walk([aid] + kids, 'down')
    reports = [g.assets[i] for i in down if (g.assets.get(i) or {}).get('type') == 'Report']
    return {
        'risk': 'High' if ungoverned or (classified and reports) else 'Medium' if classified or unclassified else 'Low',
        'sensitive': [{'id': c['id'], 'policies': g.policies(c['id'])} for c in sorted(classified, key=lambda c: c['name'])],
        'unclassified': [c['id'] for c in sorted(unclassified, key=lambda c: c['name'])],
        'ungoverned': [c['id'] for c in ungoverned],
        'reports': [r['id'] for r in reports],
        'impacted': [{'id': c['id'], 'hops': 0, 'expr': None} for c in sorted(classified, key=lambda c: c['name'])],
        'people': [{'id': u, 'roles': ['steward']} for u in sorted({c.get('steward') for c in classified if c.get('steward')})],
    }


def narrate_privacy(g, a, f):
    n = a['name']
    if not f['sensitive'] and not f['unclassified']:
        return f'**Low risk.** Nothing classified as personal or sensitive data reaches **{n}**, and no column names look personal.'
    out = []
    if f['sensitive']:
        out.append(f'**{f["risk"]} risk.** **{n}** holds or is built from {len(f["sensitive"])} column(s) classified as personal or sensitive data:')
        out.append('\n'.join(f'- {g.name(x["id"])}' + (f' — governed by {", ".join(g.name(p) for p in x["policies"])}' if x['policies'] else ' — **no policy covers it**') for x in f['sensitive'][:12]))
    if f['unclassified']:
        out.append('**Looks personal but isn\'t classified:** ' + ', '.join(g.name(i) for i in f['unclassified'][:8]) + '. A steward should classify these.')
    if f['reports'] and f['sensitive']:
        out.append('**Reports downstream:** ' + ', '.join(g.name(r) for r in f['reports']) + '. Check that they mask or aggregate this data.')
    if f['ungoverned']:
        out.append('Suggested next step: link a policy (for example a PII handling policy) to the uncovered columns on the Policies & Privacy page.')
    return '\n\n'.join(out)


def global_answer(g, intent):
    if intent == 'privacy':
        cols = [a for a in g.assets.values() if a['type'] == 'Column']
        classified = [c for c in cols if g.sensitive(c)]
        ungoverned = [c for c in classified if not g.policies(c['id'])]
        looks = [c for c in cols if not g.sensitive(c) and (LOOKS_SENSITIVE.search(c['name']) or (c.get('live') or {}).get('detected'))]
        lines = [f'**{len(classified)} column(s)** are classified as personal or sensitive data, and **{len(ungoverned)}** of them have no governing policy.']
        if ungoverned:
            lines.append('**Not covered by a policy:**\n' + '\n'.join(f'- {c["name"]}' for c in sorted(ungoverned, key=lambda c: c['name'])[:12]))
        if looks:
            lines.append(f'**{len(looks)} more column(s) look personal but aren\'t classified:**\n' + '\n'.join(f'- {c["name"]}' for c in sorted(looks, key=lambda c: c['name'])[:12]))
        return '\n\n'.join(lines), {'impacted': [{'id': c['id'], 'hops': 0} for c in (ungoverned + looks)[:20]], 'risk': 'High' if ungoverned else 'Medium' if looks else 'Low'}
    rules = g.rules
    failing = [r for r in rules if r.get('results') and r['results'][-1]['pass'] < r['threshold']]
    inc = [t for t in g.tasks if t.get('type') == 'Issue' and t.get('status') == 'Open']
    sev = {}
    for t in inc:
        sev[t.get('severity') or 'Medium'] = sev.get(t.get('severity') or 'Medium', 0) + 1
    lines = [f'**{len(failing)} of {len(rules)} rule(s)** are failing, and **{len(inc)} incident(s)** are open' + (f' ({", ".join(f"{v} {k.lower()}" for k, v in sev.items())})' if sev else '') + '.']
    if failing:
        lines.append('\n'.join(f'- {r["name"]} on {g.name(r["assetId"])}: {r["results"][-1]["pass"]:.2f}% (threshold {r["threshold"]}%)' for r in failing[:12]))
    return '\n\n'.join(lines), {'impacted': [{'id': r['assetId'], 'hops': 0} for r in failing if r['assetId'] in g.assets], 'risk': 'High' if any(t.get('severity') == 'Critical' for t in inc) else 'Medium' if failing else 'Low'}


def narrate(g, a, intent, f):
    if intent == 'privacy':
        return narrate_privacy(g, a, f)
    n = a['name']
    if intent == 'upstream':
        ups = f['upstream']
        if not ups:
            return f'Cairn has no recorded upstream sources for **{n}**. If it is loaded by a pipeline, scan that source or add a "feeds data to" relation.'
        direct = [u for u in ups if u['hops'] == 1]
        far = len(ups) - len(direct)
        lines = [f'**{n}** is built from {len(ups)} upstream asset{"s" if len(ups) != 1 else ""}: {len(direct)} direct'
                 + (f' and {far} further upstream.' if far else '.')]
        for u in direct[:6]:
            ex = f' — `{u["expr"]}`' if u.get('expr') else ''
            lines.append(f'- {g.name(u["id"])}{ex}')
        return lines[0] + ('\n\nDirectly from:\n' + '\n'.join(lines[1:]) if len(lines) > 1 else '')
    if intent == 'owner':
        o, s = a.get('owner'), a.get('steward')
        return (f'**{n}** is owned by **{g.uname(o) if o else "nobody yet"}**' + (f' and stewarded by **{g.uname(s)}**' if s else ' and has no steward') +
                f'. {len(a.get("followers") or [])} {"person follows" if len(a.get("followers") or []) == 1 else "people follow"} it.')
    if intent == 'quality':
        rs = [r for r in g.rules if r['id'] in f['rules']]
        own = [r for r in rs if r.get('assetId') == a['id']]
        if not rs:
            return f'There are no quality rules on **{n}** or anything downstream of it yet.'
        lines = [f'Quality rules covering **{n}** and what depends on it:']
        for r in (own or rs)[:10]:
            last = r['results'][-1]['pass'] if r.get('results') else None
            st = 'not run yet' if last is None else ('passing' if last >= r['threshold'] else 'FAILING') + f' at {last:.2f}% (threshold {r["threshold"]}%)'
            lines.append(f'- {r["name"]} on {g.name(r["assetId"])}: {st}')
        if f['incidents']:
            lines.append(f'\n{len(f["incidents"])} incident(s) are open on these assets.')
        return '\n'.join(lines)
    c = f['counts']
    verb = {'drop': 'Dropping', 'rename': 'Renaming', 'type': 'Changing the data type of', 'deprecate': 'Deprecating'}.get(intent, 'Changing')
    if not c['impacted']:
        return f'**Low risk.** {verb} **{n}** reaches nothing downstream in Cairn\'s lineage. Check with {g.uname(a.get("owner")) if a.get("owner") else "the owner"} that no unrecorded consumers use it.'
    out = [f'**{f["risk"]} risk.** {verb} **{n}** reaches **{c["impacted"]}** downstream asset{"s" if c["impacted"] != 1 else ""}: '
           f'{c["columns"]} column{"s" if c["columns"] != 1 else ""}, {c["tables"]} table{"s" if c["tables"] != 1 else ""} and {c["reports"]} report{"s" if c["reports"] != 1 else ""}'
           f' ({c["critical"]} critical, {c["certified"]} certified).']
    br = [x for x in f['contracts'] if x['effect'] == 'breach']
    risk = [x for x in f['contracts'] if x['effect'] != 'breach']
    if br:
        out.append('**Contracts breached:** ' + ', '.join(g.name(x['id']) for x in br) + ' — a guaranteed column would change or disappear.')
    if risk:
        out.append('**Contracts at risk:** ' + ', '.join(g.name(x['id']) for x in risk) + '.')
    reps = [x for x in f['impacted'] if g.assets[x['id']]['type'] == 'Report']
    if reps:
        out.append('**Reports affected:** ' + ', '.join(g.name(x['id']) for x in reps) + '.')
    if f['rules']:
        out.append(f'**{len(f["rules"])} quality rule(s)** run on the affected data and may need updating.')
    if f['terms']:
        out.append('**Business terms implemented here:** ' + ', '.join(g.name(t) for t in f['terms'][:6]) + '.')
    owners = [p for p in f['people'] if {'owner', 'steward'} & set(p['roles'])]
    if owners:
        out.append('**Tell these people first:** ' + ', '.join(f'{g.uname(p["id"])} ({"/".join(r for r in p["roles"] if r != "follower")})' for p in owners[:6]) + '.')
    out.append('Suggested next step: post a **Change** announcement on this asset so followers are notified, then update the contract and rules before the change ships.')
    return '\n\n'.join(out)


def _claude(question, a, intent, facts_text, local):
    """Optional: let Claude write the answer from the computed facts. Returns text or None."""
    try:
        import anthropic
    except ImportError:
        return None, 'Anthropic SDK not installed'
    if not (os.environ.get('ANTHROPIC_API_KEY') or os.environ.get('ANTHROPIC_AUTH_TOKEN')):
        return None, 'No Anthropic credentials configured'
    try:
        client = anthropic.Anthropic()
        resp = client.beta.messages.create(
            model=MODEL, max_tokens=2000,
            betas=['server-side-fallback-2026-07-01'], fallbacks='default',
            output_config={'effort': 'low'},
            system=('You are the assistant inside Cairn, a data governance catalog. Answer the user\'s question using ONLY the facts '
                    'provided, which were computed from the catalog\'s lineage, contracts, quality rules and ownership. Do not invent assets, '
                    'people or numbers. Lead with the risk level, then the most important consequences, then who to contact and a next step. '
                    'Use short paragraphs and **bold** for key names. Under 180 words.'),
            messages=[{'role': 'user', 'content': f'Question: {question}\n\nAsset: {a["name"]} ({a["type"]})\nIntent: {LABEL[intent]}\n\nFacts:\n{facts_text}\n\n'
                                                  f'Draft answer from Cairn\'s rules engine (you may rephrase and reorder it, but keep it accurate):\n{local}'}],
        )
    except anthropic.APIConnectionError:
        return None, 'Could not reach the Anthropic API'
    except anthropic.RateLimitError:
        return None, 'Anthropic API rate limit reached'
    except anthropic.APIStatusError as e:
        return None, f'Anthropic API error {e.status_code}'
    if resp.stop_reason == 'refusal':
        return None, 'The model declined to answer'
    text = ''.join(b.text for b in resp.content if b.type == 'text').strip()
    return (text or None), None


def tasks_answer(g, user):
    mine = sorted([t for t in g.tasks if t.get('status') == 'Open' and t.get('assignee') == user], key=lambda t: (t.get('dueAt') or '9999', t.get('createdAt') or ''))
    if not mine:
        return 'Nothing is waiting for you right now.', {'tasks': []}
    kinds = {}
    for t in mine:
        kinds[t.get('type')] = kinds.get(t.get('type'), 0) + 1
    label = {'Approval': 'approval', 'Issue': 'incident', 'Suggestion': 'suggested change'}
    parts = [f'{n} {label.get(k, k.lower())}{"s" if n > 1 else ""}' for k, n in kinds.items()]
    overdue = sum(1 for t in mine if t.get('dueAt') and t['dueAt'] < datetime.now(timezone.utc).isoformat())
    text = f'You have **{len(mine)}** open task{"s" if len(mine) != 1 else ""}: {", ".join(parts)}.' + (f' **{overdue}** {"is" if overdue == 1 else "are"} overdue.' if overdue else '')
    return text, {'tasks': [t['id'] for t in mine[:8]]}


def changes_answer(g, user, activity, days=7):
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    followed = {a['id'] for a in g.assets.values() if user in (a.get('followers') or [])}
    recent = [e for e in activity if (e.get('at') or '') >= since and e.get('assetId') in g.assets]
    scope = 'assets you follow'
    mine = [e for e in recent if e.get('assetId') in followed]
    if mine:
        recent = mine
    else:
        scope = 'the workspace (you don\'t follow anything that changed)' if followed else 'the workspace'
    if not recent:
        return f'Nothing changed in {scope} in the last {days} days.', {'changes': []}
    by_asset = {}
    for e in recent:
        by_asset.setdefault(e['assetId'], []).append(e)
    lines = [f'**{len(recent)}** change{"s" if len(recent) != 1 else ""} to **{len(by_asset)}** asset{"s" if len(by_asset) != 1 else ""} in {scope} over the last {days} days:']
    for aid, evs in list(by_asset.items())[:8]:
        e = evs[0]
        more = f' (+{len(evs) - 1} more)' if len(evs) > 1 else ''
        lines.append(f'- **{g.name(aid)}**: {g.uname(e.get("user")) if g.users.get(e.get("user")) else "Cairn"} {e.get("verb")}{" — " + e["detail"] if e.get("detail") else ""}{more}')
    return lines[0] + '\n\n' + '\n'.join(lines[1:]), {'impacted': [{'id': aid, 'hops': 0} for aid in list(by_asset)[:12]]}


def find_answer(g, store, question, types):
    ql = question.lower()
    want = []
    for w, t in TYPE_WORDS.items():
        if re.search(r'\b' + w + r's?\b', ql) and t not in want:
            want.append(t)
    cls = [c for c in ('PII', 'Sensitive', 'Financial', 'Confidential', 'Public') if re.search(r'\b' + c.lower() + r'\b', ql)]
    text = re.sub(r"\b(show( me)?|find|list|search( for)?|look up|where (is|are|can i find)|which|what|all|the|any|some|me|our|are|is|with|about|for|of|in|tables?|columns?|terms?|reports?|dashboards?|kpis?|policies|policy|pipelines?|models?|assets?|datasets?|code sets?|databases?|pii|sensitive|financial|confidential|public|data|do|does|we|you|have|has|got|there|exist|available|currently|please|can|could)\b", ' ', ql)
    text = re.sub(r'[^\w\s.]', ' ', text).strip()
    pool = list(g.assets.values())
    if text:
        hits = store.search(text, 200)
        rank = {h['id']: i for i, h in enumerate(hits)}
        pool = sorted([a for a in pool if a['id'] in rank], key=lambda a: rank[a['id']])
    else:
        pool.sort(key=lambda a: (a.get('tier') or 9, a['name'].lower()))
    if want:
        pool = [a for a in pool if a['type'] in want]
    if cls:
        pool = [a for a in pool if set(cls) & set(a.get('classifications') or [])]
    plural = '' if len(pool) == 1 else 's'
    what = ' or '.join(t.lower() + plural for t in want) or 'asset' + plural
    about = f' matching “{text}”' if text else ''
    flt = f' classified {", ".join(cls)}' if cls else ''
    if not pool:
        what = ' or '.join(t.lower() + 's' for t in want) or 'assets'
        return f'No {what}{flt}{about} in the catalog.', {'results': []}
    return f'Found **{len(pool)}** {what}{flt}{about}.' + (' Showing the first 12.' if len(pool) > 12 else ''), {'results': [{'id': a['id'], 'hops': 0} for a in pool[:12]]}


def answer(store, question, asset_id=None, use_model=True, user_id=None, context_asset=None):
    ws = store.collections(['assets', 'relations', 'users', 'rules', 'tasks', 'products', 'activity'])
    g = Graph(ws)
    question = (question or '').strip()[:500]
    intent = detect_intent(question)
    simple = {'tasks': lambda: tasks_answer(g, user_id), 'changes': lambda: changes_answer(g, user_id, ws['activity']),
              'find': lambda: find_answer(g, store, question, None)}
    if intent in simple and not asset_id:
        text, facts = simple[intent]()
        return {'intent': intent, 'intentLabel': LABEL[intent], 'asset': None, 'answer': text, 'facts': facts, 'source': 'cairn', 'note': None}
    targets = resolve(g, question, asset_id, store, fuzzy=intent not in ('privacy', 'quality'))
    if not targets and context_asset in g.assets and (FOLLOW_UP.search(question) or len(question.split()) <= 4):
        targets = [g.assets[context_asset]]  # a follow-up such as "and who owns it?"
    if not targets and intent in ('privacy', 'quality'):
        text, facts = global_answer(g, intent)
        return {'intent': intent, 'intentLabel': LABEL[intent], 'asset': None, 'answer': text, 'facts': facts, 'source': 'cairn', 'note': None}
    if not targets:
        return {'intent': 'help', 'intentLabel': LABEL['help'], 'asset': None, 'facts': {}, 'source': 'cairn', 'note': None,
                'answer': 'I couldn\'t tell which asset you mean. Name a table, column, term or report, for example “What breaks if I drop analytics.fact_sales.net_amount?”\n\n' + HELP}
    a = targets[0]
    if intent == 'owner':
        facts = {'people': [{'id': u, 'roles': [r]} for u, r in ((a.get('owner'), 'owner'), (a.get('steward'), 'steward')) if u]
                 + [{'id': u, 'roles': ['follower']} for u in (a.get('followers') or []) if u not in (a.get('owner'), a.get('steward'))][:4]}
    else:
        facts = privacy_facts(g, a) if intent == 'privacy' else analyse(g, a, intent)
    local = narrate(g, a, intent, facts)
    source, note = 'cairn', None
    text = local
    if use_model and intent not in ('owner',):
        brief = json.dumps({'facts': facts, 'names': {i: g.name(i) for i in [x['id'] for x in facts.get('impacted', []) + facts.get('upstream', [])] + [c['id'] for c in facts.get('contracts', [])]},
                            'people': {p['id']: g.uname(p['id']) for p in facts.get('people', [])}}, default=str)[:12000]
        ai, note = _claude(question, a, intent, brief, local)
        if ai:
            text, source = ai, MODEL
    return {'intent': intent, 'intentLabel': LABEL[intent], 'asset': a['id'], 'others': [t['id'] for t in targets[1:]], 'answer': text,
            'facts': facts, 'source': source, 'note': note}
