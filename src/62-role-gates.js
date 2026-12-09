  /* ---- role gates: hide what this role cannot do (the server enforces it too) ---- */
  const ACT_NEED = {
    'new-asset': 'editor', 'edit-asset': 'editor', 'delete-asset': 'steward', wf: 'editor', announce: 'editor', 'del-ann': 'editor', certify: 'steward',
    'add-to-product': 'editor', 'edit-product': 'editor', 'product-add': 'editor', 'product-remove': 'editor', 'delete-product': 'steward', 'edit-kpi': 'steward',
    'add-rel': 'editor', 'del-rel': 'editor', 'add-rule': 'editor', 'del-rule': 'editor', 'run-checks': 'editor', 'apply-cls': 'editor', 'add-domain': 'steward',
    'add-community': 'steward', 'add-user': 'admin', 'gl-import': 'editor', 'import-json': 'admin', reset: 'admin', 'del-contract': 'steward',
    'src-scan': 'editor', 'src-test': 'editor', 'src-add': 'admin', 'src-edit': 'admin', 'src-del': 'admin', 'src-pipeline': 'steward', 'src-badload': 'steward', 'classify-all': 'steward',
    'model-type': 'admin', 'model-rel': 'admin', 'model-wf': 'admin', 'model-type-del': 'admin', 'model-rel-del': 'admin', 'model-wf-del': 'admin', 'model-wf-toggle': 'admin', 'request-cert': 'editor',
    'add-account': 'admin', 'backup-now': 'admin', 'acct-active': 'admin', 'acct-pw': 'admin', 'set-tier': 'editor', 'acct-role': 'admin',
    'team-new': 'steward', 'team-edit': 'steward', 'team-del': 'steward', 'team-lead-toggle': 'steward', 'bulk-do': 'editor', 'bulk-toggle': 'editor', 'bulk-page': 'editor', 'bulk-all': 'editor', 'bulk-undo': 'editor',
    'sugg-accept': 'editor', 'sugg-reject': 'editor', 'sugg-edit': 'editor', 'sugg-bulk-accept': 'editor', 'sugg-bulk-reject': 'editor', 'sugg-toggle': 'editor', 'sugg-page': 'editor',
    'ai-suggest': 'editor', 'sugg-feature': 'editor', 'ai-run-open': 'steward', 'ai-run-estimate': 'steward', 'ai-run-start': 'steward', 'ai-run-scope': 'steward',
    'ai-job-cancel': 'steward', 'ai-job-poll': 'admin',
    'ai-save': 'admin', 'ai-test': 'admin', 'ai-egress': 'admin',
    'slack-add': 'admin', 'slack-edit': 'admin', 'slack-test': 'admin', 'slack-del': 'admin', 'slack-active': 'admin', 'mail-preview': 'admin',
  };
  function allowed(el) {
    if (!API.on) return true;
    const act = el.dataset.act || el.dataset.actChange;
    if (act === 'edit-contract') { const a = A(el.dataset.id); return can('steward') || !!(a && a.owner === db.currentUser); }
    if (act === 'team-member-remove' || act === 'team-add-member') return canEditMembers(T(el.dataset.id));
    if (act === 'access-provision' || act === 'access-revoke') return canManageAccess(A(el.dataset.asset));
    if (act === 'bulk-do' && el.dataset.op === 'delete') return can('steward');
    if (act === 'inc-sev' || act === 'inc-stage' || act === 'reassign') { const t = db.tasks.find((x) => x.id === el.dataset.id); return can('editor') || !!(t && t.assignee === db.currentUser); }
    const need = ACT_NEED[act];
    return !need || can(need);
  }
  function applyGates(root) {
    if (!API.on || !root) return;
    root.querySelectorAll('[data-act],[data-act-change]').forEach((el) => {
      if (allowed(el)) return;
      if (el.tagName === 'SELECT') { el.disabled = true; el.title = `Your role (${API.me.roleLabel}) can’t change this`; } else el.remove();
    });
    root.querySelectorAll('details.menu .menu-list').forEach((l) => { if (!l.children.length) l.closest('details').remove(); });
  }
