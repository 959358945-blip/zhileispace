#!/usr/bin/env python3
"""Archive real ECI ranking snapshots when the upstream ranking changes."""
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RANKINGS = ROOT / 'data' / 'model-rankings.json'
HISTORY = ROOT / 'data' / 'model-history.json'


def main():
    if not RANKINGS.exists():
        raise SystemExit('Missing data/model-rankings.json; history was not changed.')
    current = json.loads(RANKINGS.read_text(encoding='utf-8'))
    if current.get('status') != 'ok' or not isinstance(current.get('models'), list) or not current['models']:
        raise SystemExit('Ranking data is not healthy; refusing to archive an empty or invalid snapshot.')

    now = datetime.now(timezone.utc).isoformat(timespec='seconds')
    models = []
    for item in current['models']:
        name = str(item.get('model') or '').strip()
        try:
            score = round(float(item['eci']), 2)
        except (KeyError, TypeError, ValueError):
            continue
        if not name:
            continue
        models.append({'model': name, 'eci': score, 'rank': int(item.get('rank') or 0), 'lab': str(item.get('lab') or '')})
    if not models:
        raise SystemExit('No valid model rows; history was not changed.')
    models.sort(key=lambda x: (x['rank'] or 10**9, -x['eci'], x['model'].lower()))

    if HISTORY.exists():
        try:
            history = json.loads(HISTORY.read_text(encoding='utf-8'))
        except Exception:
            raise SystemExit('Existing model-history.json is unreadable; refusing to overwrite it.')
    else:
        history = {'schema_version': 1, 'provider': 'Epoch AI', 'source_url': current.get('source_url', 'https://epoch.ai/data/eci_scores.csv'), 'snapshots': [], 'first_seen': {}}

    if not isinstance(history.get('snapshots'), list) or not isinstance(history.get('first_seen'), dict):
        raise SystemExit('Existing history schema is invalid; refusing to overwrite it.')

    first_seen = history['first_seen']
    for item in models:
        first_seen.setdefault(item['model'], now)

    previous = history['snapshots'][-1] if history['snapshots'] else None
    previous_signature = [(m.get('model'), m.get('eci'), m.get('rank')) for m in (previous or {}).get('models', [])]
    current_signature = [(m['model'], m['eci'], m['rank']) for m in models]
    ranking_changed = current_signature != previous_signature
    previous_day = str((previous or {}).get('captured_at') or '')[:10]
    current_day = now[:10]
    # The workflow checks rankings every two hours. Archive at least one real
    # snapshot per UTC day, even when ECI scores/ranks are unchanged. Also keep
    # additional snapshots when the ranking genuinely changes during a day.
    daily_due = previous is None or previous_day != current_day
    should_archive = previous is None or ranking_changed or daily_due
    new_names = [m['model'] for m in models if not previous or m['model'] not in {p.get('model') for p in previous.get('models', [])}]

    if should_archive:
        reason = 'initial' if previous is None else ('ranking_changed' if ranking_changed else 'daily')
        history['snapshots'].append({
            'captured_at': now,
            'capture_reason': reason,
            'source_updated_at': current.get('source_updated_at'),
            'last_checked_at': current.get('last_checked_at'),
            'model_count': len(models),
            'new_models': new_names,
            'models': models
        })
        # Keep the file compact while retaining a useful long-term trend window.
        history['snapshots'] = history['snapshots'][-1000:]
        print(f"Archived {reason} snapshot: {len(models)} models; {len(new_names)} newly observed.")
    else:
        print('Daily snapshot already exists and rankings are unchanged; no duplicate snapshot added.')

    history.update({
        'schema_version': 1,
        'provider': 'Epoch AI',
        'source_url': current.get('source_url', 'https://epoch.ai/data/eci_scores.csv'),
        'updated_at': now,
        'last_checked_at': current.get('last_checked_at'),
        'snapshot_count': len(history['snapshots']),
        'tracked_model_count': len(first_seen),
        'first_seen': first_seen
    })
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(history, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
