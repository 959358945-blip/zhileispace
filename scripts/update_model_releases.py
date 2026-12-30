#!/usr/bin/env python3
"""Build a transparent model release/first-observed feed from existing Epoch AI data."""
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RANKINGS = ROOT / 'data' / 'model-rankings.json'
HISTORY = ROOT / 'data' / 'model-history.json'
OUT = ROOT / 'data' / 'model-releases.json'

def read_json(path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except Exception as exc:
        raise SystemExit(f'{path.relative_to(ROOT)} is unreadable; refusing to overwrite release data: {exc}')

def main():
    ranking = read_json(RANKINGS, {})
    if ranking.get('status') != 'ok' or not isinstance(ranking.get('models'), list) or not ranking['models']:
        raise SystemExit('Ranking data is not healthy; release feed was not changed.')
    history = read_json(HISTORY, {})
    first_seen = history.get('first_seen', {}) if isinstance(history, dict) else {}
    if not isinstance(first_seen, dict):
        first_seen = {}
    entries = []
    for model in ranking['models']:
        name = str(model.get('model') or '').strip()
        if not name:
            continue
        release_date = str(model.get('release_date') or '').strip()
        entries.append({
            'model': name,
            'lab': str(model.get('lab') or '').strip(),
            'eci': model.get('eci'),
            'rank': model.get('rank'),
            'release_date': release_date or None,
            'first_observed_at': first_seen.get(name),
            'release_date_source': 'Epoch AI ECI' if release_date else None,
        })
    # Official release dates first (newest first); then first-observed records.
    def key(item):
        return (item['release_date'] or '', item['first_observed_at'] or '', item['model'].lower())
    entries.sort(key=key, reverse=True)
    previous = read_json(OUT, {})
    payload = {
        'schema_version': 1,
        'status': 'ok',
        'provider': 'Epoch AI ECI + AI Navigator observation log',
        'source_url': ranking.get('source_url'),
        'source_page': ranking.get('source_page'),
        'source_updated_at': ranking.get('source_updated_at'),
        'last_checked_at': ranking.get('last_checked_at'),
        'updated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'model_count': len(entries),
        'official_release_date_count': sum(bool(x['release_date']) for x in entries),
        'first_observed_count': sum(bool(x['first_observed_at']) for x in entries),
        'models': entries,
        'notes': [
            'Official release dates are shown only when supplied by Epoch AI ECI.',
            'First observed means the first time AI Navigator recorded a model in its available history; it is not the official launch date.',
            'Models without a source release date are not assigned an estimated launch date.'
        ]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"Updated model release feed: {len(entries)} models; {payload['official_release_date_count']} source release dates.")

if __name__ == '__main__':
    main()
