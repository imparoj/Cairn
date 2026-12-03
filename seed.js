/* Cairn — demo seed data. Fictional company ("Harbor Outfitters"), fictional people. */
window.CairnSeed = function () {
  let s = 1337;
  const rand = () => {
    s = (s + 0x6d2b79f5) | 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const DAY = 864e5;
  const today = new Date();
  today.setHours(9, 0, 0, 0);
  const daysAgo = (n) => new Date(today.getTime() - n * DAY).toISOString();

  const users = [
    { id: 'u1', name: 'Priya Raman', role: 'Chief Data Officer' },
    { id: 'u2', name: 'Marcus Bell', role: 'Data Steward · Finance' },
    { id: 'u3', name: 'Elena Ortiz', role: 'Data Steward · Customer' },
    { id: 'u4', name: 'Tom Okafor', role: 'Data Engineer' },
    { id: 'u5', name: 'Grace Lin', role: 'BI Analyst' },
    { id: 'u6', name: 'Sam Whitaker', role: 'Privacy Officer' },
  ];

  const communities = [
    { id: 'cm_fin', name: 'Finance', description: 'Revenue, margin and financial reporting definitions.' },
    { id: 'cm_cus', name: 'Customer', description: 'Customer identity, profile and engagement data.' },
    { id: 'cm_sal', name: 'Sales & Marketing', description: 'Orders, commercial performance and campaign metrics.' },
    { id: 'cm_gov', name: 'Data Office', description: 'Enterprise data platforms, privacy and reference data.' },
  ];

  const domains = [
    { id: 'dm_cg', name: 'Customer Glossary', type: 'Glossary', communityId: 'cm_cus' },
    { id: 'dm_fg', name: 'Finance Glossary', type: 'Glossary', communityId: 'cm_fin' },
    { id: 'dm_sg', name: 'Sales Metrics', type: 'Glossary', communityId: 'cm_sal' },
    { id: 'dm_crm', name: 'CRM (PostgreSQL)', type: 'Physical Data Dictionary', communityId: 'cm_cus' },
    { id: 'dm_edw', name: 'Enterprise Warehouse', type: 'Physical Data Dictionary', communityId: 'cm_gov' },
    { id: 'dm_bi', name: 'BI Reports', type: 'Report Catalog', communityId: 'cm_sal' },
    { id: 'dm_pol', name: 'Privacy & Retention', type: 'Policy Set', communityId: 'cm_gov' },
    { id: 'dm_ref', name: 'Reference Data', type: 'Reference Data', communityId: 'cm_gov' },
  ];

  const assets = [];
  const add = (id, name, type, domainId, status, description, o = {}) =>
    assets.push({
      id, name, type, domainId, status, description,
      owner: o.owner || null,
      steward: o.steward || null,
      classifications: o.cls || [],
      attrs: o.attrs || {},
      createdAt: daysAgo(o.age || 90),
      updatedAt: daysAgo(o.upd != null ? o.upd : Math.floor(rand() * 25) + 1),
      comments: o.comments || [],
    });

  // Business terms & KPIs
  add('t_customer', 'Customer', 'Business Term', 'dm_cg', 'Accepted',
    'A person or organization that has purchased at least one product or holds an active account with Harbor Outfitters.',
    { owner: 'u1', steward: 'u3', attrs: { Synonyms: 'Client, Account holder', Example: 'A shopper who completed checkout online' } });
  add('t_active', 'Active Customer', 'Business Term', 'dm_cg', 'Under Review',
    'A Customer with at least one completed, non-refunded order in the trailing 12 months.',
    { owner: 'u1', steward: 'u3', upd: 1, attrs: { Synonyms: 'Engaged customer', 'Calculation window': 'Trailing 12 months' },
      comments: [{ id: 'cm1', user: 'u5', at: daysAgo(1), text: 'Should store pickups count as completed orders? BI currently includes them.' }] });
  add('t_email', 'Email Address', 'Business Term', 'dm_cg', 'Accepted',
    'The primary electronic mail address a Customer has provided for transactional and marketing communication.',
    { owner: 'u1', steward: 'u3', cls: ['PII'], attrs: { Format: 'RFC 5322 address' } });
  add('t_dob', 'Date of Birth', 'Business Term', 'dm_cg', 'Accepted',
    'The calendar date on which a Customer was born, as self-reported during account registration.',
    { owner: 'u6', steward: 'u3', cls: ['PII', 'Sensitive'] });
  add('t_clv', 'Customer Lifetime Value', 'Business Term', 'dm_cg', 'Candidate',
    'The projected net revenue a Customer will generate over the full duration of the relationship.',
    { owner: 'u2', steward: 'u3', upd: 3 });
  add('t_netrev', 'Net Revenue', 'Business Term', 'dm_fg', 'Accepted',
    'Gross sales less returns, discounts and allowances, recognized at the time of shipment.',
    { owner: 'u2', steward: 'u2', cls: ['Financial'], attrs: { 'Accounting standard': 'ASC 606', Currency: 'USD' } });
  add('t_gm', 'Gross Margin', 'Business Term', 'dm_fg', 'Under Review',
    'Net Revenue minus cost of goods sold, expressed as a percentage of Net Revenue.',
    { owner: 'u2', steward: 'u2', cls: ['Financial'], upd: 2 });
  add('t_order', 'Order', 'Business Term', 'dm_sg', 'Accepted',
    'A confirmed request by a Customer to purchase one or more products, identified by a unique order number.',
    { owner: 'u5', steward: 'u5' });
  add('k_churn', 'Churn Rate', 'KPI', 'dm_sg', 'Accepted',
    'Share of customers active at the start of a period who are no longer Active Customers at the end of it.',
    { owner: 'u1', steward: 'u5', attrs: { Formula: 'lost_customers / active_customers_at_start', Target: '< 8% annually', Frequency: 'Monthly' } });
  add('k_aov', 'Average Order Value', 'KPI', 'dm_sg', 'Candidate',
    'Net Revenue divided by the number of Orders in the period.',
    { owner: 'u5', steward: 'u5', attrs: { Formula: 'net_revenue / order_count', Frequency: 'Weekly' } });

  // Policies & reference data
  add('p_pii', 'PII Handling Policy', 'Policy', 'dm_pol', 'Accepted',
    'Personal data may only be accessed by roles with a documented business need, must be encrypted at rest, and must never be exported to unmanaged tools.',
    { owner: 'u6', steward: 'u6', attrs: { 'Review cycle': 'Annual', Regulation: 'GDPR, CCPA' } });
  add('p_ret', 'Data Retention Policy', 'Policy', 'dm_pol', 'Accepted',
    'Customer transaction records are retained for 7 years; inactive customer profiles are anonymized after 3 years without activity.',
    { owner: 'u6', steward: 'u6', attrs: { 'Retention (transactions)': '7 years', 'Retention (profiles)': '3 years inactive' } });
  add('p_mask', 'Customer Data Masking Standard', 'Policy', 'dm_pol', 'Under Review',
    'Direct identifiers must be hashed or masked in all non-production and analytical environments.',
    { owner: 'u6', steward: 'u4', upd: 4 });
  add('r_country', 'ISO Country Codes', 'Code Set', 'dm_ref', 'Accepted',
    'Two-letter country codes used for shipping and billing addresses.',
    { owner: 'u1', steward: 'u4', attrs: { Source: 'ISO 3166-1 alpha-2', Values: '249' } });

  // Technical: databases, tables, columns
  add('db_crm', 'crm_prod', 'Database', 'dm_crm', 'Accepted', 'Operational CRM database backing the storefront and customer service tools.',
    { owner: 'u4', steward: 'u4', attrs: { Platform: 'PostgreSQL 15', Environment: 'Production' } });
  add('db_edw', 'edw', 'Database', 'dm_edw', 'Accepted', 'Enterprise data warehouse — single source for analytics and reporting.',
    { owner: 'u4', steward: 'u4', attrs: { Platform: 'Cloud warehouse', Environment: 'Production' } });

  const T = (id, name, dom, desc, rows, steward) =>
    add(id, name, 'Table', dom, 'Accepted', desc, { owner: 'u4', steward, attrs: { 'Row count': rows, 'Refresh': dom === 'dm_crm' ? 'Real-time' : 'Daily 02:00 UTC' } });
  T('tb_cust', 'crm.customers', 'dm_crm', 'One row per registered customer account.', '1,284,511', 'u3');
  T('tb_ord', 'crm.orders', 'dm_crm', 'One row per order placed through any channel.', '9,402,177', 'u4');
  T('tb_items', 'crm.order_items', 'dm_crm', 'Line items belonging to each order.', '27,950,403', 'u4');
  T('tb_stgc', 'staging.stg_customers', 'dm_edw', 'Cleansed and de-duplicated customer records.', '1,279,004', 'u4');
  T('tb_stgo', 'staging.stg_orders', 'dm_edw', 'Orders joined with line items, currency-normalized.', '9,401,950', 'u4');
  T('tb_dimc', 'analytics.dim_customer', 'dm_edw', 'Customer dimension with pseudonymized identifiers.', '1,279,004', 'u3');
  T('tb_fact', 'analytics.fact_sales', 'dm_edw', 'Sales fact at order-line grain.', '27,948,812', 'u2');
  T('tb_mart', 'marts.revenue_monthly', 'dm_edw', 'Monthly revenue aggregated by region and channel.', '4,320', 'u2');

  const Col = (id, name, dom, type, desc, cls = [], steward = 'u4') =>
    add(id, name, 'Column', dom, 'Accepted', desc, { owner: 'u4', steward, cls, attrs: { 'Data type': type, Nullable: cls.length ? 'No' : 'Yes' } });
  Col('c_cid', 'crm.customers.customer_id', 'dm_crm', 'BIGINT', 'Surrogate key of the customer account.');
  Col('c_email', 'crm.customers.email', 'dm_crm', 'VARCHAR(320)', 'Primary email captured at registration.', ['PII'], 'u3');
  Col('c_name', 'crm.customers.full_name', 'dm_crm', 'VARCHAR(200)', 'Customer first and last name.', ['PII'], 'u3');
  Col('c_dob', 'crm.customers.date_of_birth', 'dm_crm', 'DATE', 'Self-reported date of birth.', [], 'u3');
  Col('c_ckey', 'analytics.dim_customer.customer_key', 'dm_edw', 'BIGINT', 'Warehouse surrogate key for customer.');
  Col('c_ehash', 'analytics.dim_customer.email_hash', 'dm_edw', 'CHAR(64)', 'SHA-256 hash of normalized email.', [], 'u3');
  Col('c_net', 'analytics.fact_sales.net_amount', 'dm_edw', 'DECIMAL(18,2)', 'Line amount after discounts and returns.', ['Financial'], 'u2');
  Col('c_odate', 'analytics.fact_sales.order_date', 'dm_edw', 'DATE', 'Date the order was placed (UTC).');
  Col('c_rev', 'marts.revenue_monthly.net_revenue', 'dm_edw', 'DECIMAL(18,2)', 'Sum of net_amount for the month.', ['Financial'], 'u2');

  // Reports
  add('rp_exec', 'Executive Revenue Dashboard', 'Report', 'dm_bi', 'Accepted',
    'Weekly leadership view of revenue, margin and order trends by region.',
    { owner: 'u1', steward: 'u5', attrs: { Tool: 'BI platform', Audience: 'Executive team', Refresh: 'Daily' } });
  add('rp_churn', 'Customer Churn Analysis', 'Report', 'dm_bi', 'Accepted',
    'Cohort-based view of customer retention and churn drivers.',
    { owner: 'u3', steward: 'u5', attrs: { Tool: 'BI platform', Audience: 'Customer team', Refresh: 'Weekly' } });

  let rid = 0;
  const relations = [];
  const R = (type, source, target) => relations.push({ id: 'r' + ++rid, type, source, target });
  ['tb_cust', 'tb_ord', 'tb_items'].forEach((t) => R('contains', 'db_crm', t));
  ['tb_stgc', 'tb_stgo', 'tb_dimc', 'tb_fact', 'tb_mart'].forEach((t) => R('contains', 'db_edw', t));
  ['c_cid', 'c_email', 'c_name', 'c_dob'].forEach((c) => R('contains', 'tb_cust', c));
  ['c_ckey', 'c_ehash'].forEach((c) => R('contains', 'tb_dimc', c));
  ['c_net', 'c_odate'].forEach((c) => R('contains', 'tb_fact', c));
  R('contains', 'tb_mart', 'c_rev');

  [['tb_cust', 'tb_stgc'], ['tb_ord', 'tb_stgo'], ['tb_items', 'tb_stgo'], ['tb_stgc', 'tb_dimc'], ['tb_stgo', 'tb_fact'],
   ['tb_dimc', 'tb_fact'], ['tb_fact', 'tb_mart'], ['tb_dimc', 'rp_churn'], ['tb_fact', 'rp_churn'], ['tb_mart', 'rp_exec'],
   ['c_email', 'c_ehash'], ['c_net', 'c_rev']].forEach(([a, b]) => R('feeds', a, b));

  [['c_cid', 't_customer'], ['tb_cust', 't_customer'], ['c_email', 't_email'], ['c_ehash', 't_email'], ['c_dob', 't_dob'],
   ['c_net', 't_netrev'], ['c_rev', 't_netrev'], ['tb_ord', 't_order'], ['rp_churn', 'k_churn'], ['rp_exec', 't_netrev']]
    .forEach(([a, b]) => R('represents', a, b));

  [['p_pii', 't_email'], ['p_pii', 't_dob'], ['p_mask', 'c_email'], ['p_ret', 'tb_cust'], ['p_ret', 'tb_ord']]
    .forEach(([a, b]) => R('governs', a, b));

  [['t_active', 't_customer'], ['t_clv', 't_customer'], ['k_churn', 't_active'], ['t_gm', 't_netrev'], ['k_aov', 't_order'], ['k_aov', 't_netrev']]
    .forEach(([a, b]) => R('related', a, b));

  const series = (base, vol) => {
    const out = [];
    let v = base;
    for (let i = 13; i >= 0; i--) {
      v = Math.max(80, Math.min(100, v + (rand() - 0.5) * vol));
      out.push({ date: daysAgo(i).slice(0, 10), pass: +v.toFixed(2) });
    }
    return out;
  };
  const rules = [
    { id: 'q1', name: 'Email format is valid', assetId: 'c_email', dimension: 'Validity', threshold: 98, results: series(96.6, 0.8) },
    { id: 'q2', name: 'customer_id is unique', assetId: 'c_cid', dimension: 'Uniqueness', threshold: 100, results: series(99.7, 0.15) },
    { id: 'q3', name: 'net_amount is populated', assetId: 'c_net', dimension: 'Completeness', threshold: 99, results: series(99.5, 0.3) },
    { id: 'q4', name: 'Loaded within 24 hours', assetId: 'tb_fact', dimension: 'Timeliness', threshold: 95, results: series(98, 1.5) },
    { id: 'q5', name: 'Revenue reconciles to ledger', assetId: 'c_rev', dimension: 'Consistency', threshold: 99.5, results: series(99.8, 0.2) },
    { id: 'q6', name: 'Date of birth in plausible range', assetId: 'c_dob', dimension: 'Validity', threshold: 99, results: series(98.4, 0.6) },
    { id: 'q7', name: 'order_date not in the future', assetId: 'c_odate', dimension: 'Accuracy', threshold: 99.9, results: series(100, 0.05) },
  ];
  rules.forEach((r) => r.results.forEach((x) => (x.pass = Math.min(100, x.pass))));

  const tasks = [
    { id: 'tk1', type: 'Approval', title: 'Approve “Active Customer”', assetId: 't_active', assignee: 'u1', status: 'Open', createdAt: daysAgo(1), createdBy: 'u3',
      note: 'Updated definition aligns with finance’s 12-month window. Please review and approve.' },
    { id: 'tk2', type: 'Approval', title: 'Approve “Gross Margin”', assetId: 't_gm', assignee: 'u2', status: 'Open', createdAt: daysAgo(2), createdBy: 'u2',
      note: 'Confirm whether freight costs are part of COGS for this definition.' },
    { id: 'tk3', type: 'Issue', title: 'Duplicate customer_id values detected', assetId: 'c_cid', assignee: 'u4', status: 'Open', createdAt: daysAgo(3), createdBy: 'u5',
      note: 'Uniqueness rule has been below 100% for several days. Likely caused by the guest-checkout merge job.' },
    { id: 'tk4', type: 'Approval', title: 'Approve “Customer Data Masking Standard”', assetId: 'p_mask', assignee: 'u6', status: 'Open', createdAt: daysAgo(4), createdBy: 'u4',
      note: 'Draft standard ready for privacy review.' },
    { id: 'tk5', type: 'Issue', title: 'Email validity below threshold', assetId: 'c_email', assignee: 'u3', status: 'Open', createdAt: daysAgo(5), createdBy: 'u1',
      note: 'Roughly 3% of emails fail format validation; check the legacy import from 2019.' },
    { id: 'tk6', type: 'Approval', title: 'Approve “Net Revenue”', assetId: 't_netrev', assignee: 'u1', status: 'Done', resolution: 'Approved', createdAt: daysAgo(30), closedAt: daysAgo(28), createdBy: 'u2' },
  ];

  const activity = [
    { id: 'e1', at: daysAgo(0.2), user: 'u3', assetId: 't_active', assetName: 'Active Customer', verb: 'submitted for review' },
    { id: 'e2', at: daysAgo(1), user: 'u5', assetId: 't_active', assetName: 'Active Customer', verb: 'commented on' },
    { id: 'e3', at: daysAgo(2), user: 'u2', assetId: 't_gm', assetName: 'Gross Margin', verb: 'submitted for review' },
    { id: 'e4', at: daysAgo(3), user: 'u5', assetId: 'c_cid', assetName: 'crm.customers.customer_id', verb: 'raised an issue on' },
    { id: 'e5', at: daysAgo(3.5), user: 'u2', assetId: 't_clv', assetName: 'Customer Lifetime Value', verb: 'created' },
    { id: 'e6', at: daysAgo(4), user: 'u4', assetId: 'p_mask', assetName: 'Customer Data Masking Standard', verb: 'submitted for review' },
    { id: 'e7', at: daysAgo(6), user: 'u4', assetId: 'c_ehash', assetName: 'analytics.dim_customer.email_hash', verb: 'added lineage to' },
    { id: 'e8', at: daysAgo(28), user: 'u1', assetId: 't_netrev', assetName: 'Net Revenue', verb: 'approved' },
  ];

  return { version: 1, currentUser: 'u1', users, communities, domains, assets, relations, rules, tasks, activity };
};
