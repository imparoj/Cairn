"""Small helpers shared by the Phase 1 tests."""
import suggestions


def mk(store, asset, field, proposed, **kw):
    return suggestions.create(store, feature=kw.pop('feature', 'classify'), asset_id=asset, field=field, proposed=proposed, model=kw.pop('model', 'claude-haiku-5-5'), **kw)
