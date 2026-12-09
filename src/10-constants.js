  /* ---------------- constants ---------------- */
  const TYPE_META = {
    'Business Term': { color: '#7c4dce', abbr: 'BT', group: 'Business' },
    'KPI': { color: '#c2457f', abbr: 'KPI', group: 'Business' },
    'Policy': { color: '#b06f12', abbr: 'PO', group: 'Governance' },
    'Code Set': { color: '#7d6440', abbr: 'CS', group: 'Governance' },
    'Database': { color: '#2f63b0', abbr: 'DB', group: 'Technical' },
    'Table': { color: '#22809f', abbr: 'TB', group: 'Technical' },
    'Column': { color: '#2f8a76', abbr: 'CO', group: 'Technical' },
    'Report': { color: '#c75b25', abbr: 'RP', group: 'Analytics' },
  };
  const BIZ = ['Business Term', 'KPI'];
  const LINEAGE_TYPES = ['Database', 'Table', 'Column', 'Report'];
  const STATUSES = ['Candidate', 'Under Review', 'Accepted', 'Rejected', 'Deprecated'];
  const STATUS_CLS = { Candidate: 'grey', 'Under Review': 'warn', Accepted: 'ok', Rejected: 'bad', Deprecated: 'muted' };
  const REL = {
    contains: { fwd: 'contains', rev: 'is part of' },
    feeds: { fwd: 'feeds data to', rev: 'receives data from' },
    represents: { fwd: 'represents', rev: 'is represented by' },
    governs: { fwd: 'governs', rev: 'is governed by' },
    related: { fwd: 'relates to', rev: 'is related to' },
  };
  const CLASSIFICATIONS = ['PII', 'Sensitive', 'Confidential', 'Financial', 'Public'];
  const DIMENSIONS = ['Completeness', 'Validity', 'Uniqueness', 'Timeliness', 'Consistency', 'Accuracy'];
  const DOMAIN_TYPES = ['Glossary', 'Physical Data Dictionary', 'Report Catalog', 'Policy Set', 'Reference Data'];
  const TIERS = { 1: 'Critical', 2: 'High', 3: 'Medium', 4: 'Low' };
  const INC_STAGES = ['New', 'Acknowledged', 'Investigating', 'Resolved'];
  const SEVERITIES = ['Critical', 'High', 'Medium', 'Low'];
  const SEV_CLS = { Critical: 'bad', High: 'warn', Medium: 'info', Low: 'grey' };
  const RESOLUTIONS = ['Fixed at source', 'Fixed in pipeline', 'Threshold adjusted', 'False positive', 'Duplicate'];
  const PRODUCT_STAGES = ['Ideation', 'Design', 'Beta', 'Production', 'Retired'];
  const PRODUCT_CLS = { Ideation: 'grey', Design: 'info', Beta: 'warn', Production: 'ok', Retired: 'muted' };
  const ANN_KINDS = ['Notice', 'Change', 'Outage'];
  const AVATAR_COLORS = ['#0f6e6a', '#7c4dce', '#2f63b0', '#c75b25', '#c2457f', '#2f8a76', '#b06f12'];
  const KPI_METRICS = {
    description: ['Description coverage', 'Assets with a meaningful description (20+ characters)'],
    owner: ['Ownership coverage', 'Assets with an accountable owner'],
    tier: ['Criticality assigned', 'Non-column assets with a criticality tier'],
    certified: ['Critical assets certified', 'Tier 1 assets that carry certification'],
    governed: ['Sensitive data governed', 'PII / sensitive assets covered by a policy'],
    glossary: ['Glossary accepted', 'Business terms & KPIs in Accepted status'],
    quality: ['Data quality score', 'Average of the latest result of every rule'],
  };

  const ICONS = {
    home: 'M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z',
    catalog: 'M12 3l9 5-9 5-9-5zM3 13l9 5 9-5M3 17.5l9 5 9-5',
    glossary: 'M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3zM5 17a3 3 0 0 1 3-3h11',
    domains: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z',
    lineage: 'M3 5h5v4H3zM16 15h5v4h-5zM16 5h5v4h-5zM8 7h8M8 7c4 0 4 10 8 10',
    quality: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6zM8.5 12l2.5 2.5 4.5-5',
    policies: 'M6 11h12v9H6zM8 11V8a4 4 0 0 1 8 0v3M12 15v2',
    insights: 'M4 20V11M10 20V5M16 20v-6M21 20H3',
    tasks: 'M10 6h10M10 12h10M10 18h10M4 6l1.2 1.2L7.5 5M4 12l1.2 1.2L7.5 11M4 18l1.2 1.2L7.5 17',
    settings: 'M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1M15 4v4M9 10v4M17 16v4',
    plus: 'M12 5v14M5 12h14',
    search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4',
    download: 'M12 4v11M7 10l5 5 5-5M5 20h14',
    play: 'M7 5l12 7-12 7z',
    star: 'M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z',
    up: 'M12 5l6 7h-4v7h-4v-7H6z',
    down: 'M12 19l-6-7h4V5h4v7h4z',
    megaphone: 'M3 10v4h4l6 4V6L7 10zM16 9a4 4 0 0 1 0 6',
    cert: 'M12 3l2.3 1.7 2.8-.2.9 2.7 2.3 1.6-.9 2.7.9 2.7-2.3 1.6-.9 2.7-2.8-.2L12 21l-2.3-1.7-2.8.2-.9-2.7-2.3-1.6.9-2.7-.9-2.7 2.3-1.6.9-2.7 2.8.2zM8.8 12l2.2 2.2 4.2-4.4',
    product: 'M12 3l8 4.5v9L12 21l-8-4.5v-9zM12 12l8-4.5M12 12v9M12 12L4 7.5',
    bell: 'M6 16v-5a6 6 0 0 1 12 0v5l1.5 2h-15zM10 20a2 2 0 0 0 4 0',
    contract: 'M7 3h7l4 4v14H7zM14 3v4h4M10 12h5M10 16h5',
    sources: 'M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3',
    ask: 'M4 5h16v11H10l-5 4v-4H4zM8 9h8M8 12.5h5',
    logout: 'M14 4h5v16h-5M10 8l-4 4 4 4M6 12h10',
    model: 'M4 4h6v5H4zM14 4h6v5h-6zM9 15h6v5H9zM7 9v3h10V9M12 12v3',
    history: 'M4 12a8 8 0 1 0 2.3-5.6M4 4v4h4M12 8v4l3 2',
    send: 'M12 19V5M6 11l6-6 6 6',
    overview: 'M4 18a8 8 0 1 1 16 0M12 18l4-5M4 21h16',
    teams: 'M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM3 19c0-3 2.7-5 6-5s6 2 6 5M16.5 11a2.5 2.5 0 1 0 0-5M17 14c2.4.3 4 2 4 5',
    access: 'M7 11V8a5 5 0 0 1 10 0v3M5 11h14v9H5zM12 15v2',
    sparkle: 'M12 3l1.8 5.7L19.5 10.5l-5.7 1.8L12 18l-1.8-5.7L4.5 10.5l5.7-1.8zM19 16l.7 2.3L22 19l-2.3.7L19 22l-.7-2.3L16 19l2.3-.7z',
  };
  const ic = (n) => `<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${ICONS[n]}"/></svg>`;
