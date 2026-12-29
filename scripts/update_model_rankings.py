#!/usr/bin/env python3
"""Refresh AI Navigator model rankings from public, attributed data sources."""
import csv
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "model-rankings.json"
ECI_CSV_URL = "https://epoch.ai/data/eci_scores.csv"
ECI_PAGE_URL = "https://epoch.ai/eci"
OPENROUTER_URL = "https://openrouter.ai/api/v1/datasets/rankings-daily"
USER_AGENT = "AI-Navigator-Model-Rankings/11.0 (+https://zhilei.is-a.dev/)"

def fetch(url, headers=None, timeout=45):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        body = response.read()
        return body, dict(response.headers.items())

def normalise_key(value):
    return re.sub(r"[^a-z0-9]+", "", str(value).lower())

def find_field(fields, exact=(), contains=(), excludes=()):
    normalised = [(f, normalise_key(f)) for f in fields]
    for wanted in exact:
        for original, norm in normalised:
            if norm == wanted:
                return original
    for original, norm in normalised:
        if any(token in norm for token in contains) and not any(token in norm for token in excludes):
            return original
    return None

def as_float(value):
    if value is None:
        return None
    s = str(value).strip().replace(",", "")
    if not s or s.lower() in {"na", "n/a", "nan", "null", "none", "-"}:
        return None
    try:
        return float(s)
    except ValueError:
        return None

def as_int(value):
    v = as_float(value)
    return int(v) if v is not None else None

def extract_source_date(html_text, headers):
    plain = unescape(re.sub(r"<[^>]+>", " ", html_text))
    plain = re.sub(r"\s+", " ", plain)
    match = re.search(r"ECI model scores\s+CSV,\s*Updated\s+([A-Za-z]+\s+\d{1,2},\s+\d{4})", plain, re.I)
    if match:
        return match.group(1)
    return headers.get("Last-Modified") or headers.get("last-modified") or "Epoch AI 未提供单独更新时间"

def parse_eci_csv(raw):
    text = raw.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise RuntimeError("Epoch ECI CSV 没有可识别的表头。")
    fields = reader.fieldnames
    model_field = find_field(fields, exact=("model", "modelname", "name"), contains=("model",))
    lab_field = find_field(fields, exact=("lab", "organization", "org", "company"), contains=("organization", "lab"))
    score_field = find_field(fields, exact=("eci", "generaleci", "eciscore"), contains=("generaleci",), excludes=("low", "high", "ci", "count"))
    if not score_field:
        score_field = find_field(fields, contains=("eci",), excludes=("low", "high", "ci", "count", "math", "swe", "software", "cyber"))
    if not model_field or not score_field:
        raise RuntimeError("Epoch ECI CSV 字段结构发生变化，未能安全识别模型名或综合 ECI 分数；为避免生成错误排名，本次不会覆盖旧数据。")
    low_field = next((f for f in fields if "eci" in normalise_key(f)
                      and any(t in normalise_key(f) for t in ("cilow", "lower", "low"))
                      and not any(t in normalise_key(f) for t in ("math", "swe", "software", "cyber"))), None)
    high_field = next((f for f in fields if "eci" in normalise_key(f)
                       and any(t in normalise_key(f) for t in ("cihigh", "upper", "high"))
                       and not any(t in normalise_key(f) for t in ("math", "swe", "software", "cyber"))), None)
    benchmark_field = find_field(fields, exact=("benchmarks", "nbenchmarks", "numbenchmarks", "benchmarkcount"), contains=("benchmarkcount", "nbenchmarks", "numbenchmarks"))
    release_field = find_field(fields, exact=("releasedate", "release"), contains=("releasedate", "released"))
    math_field = next((f for f in fields if "math" in normalise_key(f) and "eci" in normalise_key(f)
                       and not any(t in normalise_key(f) for t in ("cilow", "cihigh", "lower", "upper", "low", "high", "count"))), None)
    swe_field = next((f for f in fields if ("swe" in normalise_key(f) or "softwareengineering" in normalise_key(f))
                      and "eci" in normalise_key(f)
                      and not any(t in normalise_key(f) for t in ("cilow", "cihigh", "lower", "upper", "low", "high", "count"))), None)
    rows = []
    for row in reader:
        model = (row.get(model_field) or "").strip()
        score = as_float(row.get(score_field))
        if not model or score is None:
            continue
        item = {
            "model": model,
            "lab": (row.get(lab_field) or "").strip() if lab_field else "",
            "eci": round(score, 2),
            "eci_ci_low": as_float(row.get(low_field)) if low_field else None,
            "eci_ci_high": as_float(row.get(high_field)) if high_field else None,
            "benchmarks": as_int(row.get(benchmark_field)) if benchmark_field else None,
            "release_date": (row.get(release_field) or "").strip() if release_field else ""
        }
        domains = {}
        if math_field and math_field != score_field:
            val = as_float(row.get(math_field))
            if val is not None:
                domains["math"] = round(val, 2)
        if swe_field and swe_field != score_field:
            val = as_float(row.get(swe_field))
            if val is not None:
                domains["software_engineering"] = round(val, 2)
        if domains:
            item["domain_scores"] = domains
        rows.append(item)
    if not rows:
        raise RuntimeError("Epoch ECI CSV 已下载，但没有解析出有效模型分数；为避免空榜覆盖，本次更新中止。")
    rows.sort(key=lambda x: x["eci"], reverse=True)
    for i, row in enumerate(rows, start=1):
        row["rank"] = i
    return rows

def fetch_openrouter(api_key, today):
    start = today - timedelta(days=6)
    params = urllib.parse.urlencode({"start_date": start.isoformat(), "end_date": today.isoformat()})
    headers = {"Authorization": "Bearer " + api_key, "Accept": "application/json"}
    raw, _ = fetch(OPENROUTER_URL + "?" + params, headers=headers)
    payload = json.loads(raw.decode("utf-8"))
    totals = defaultdict(int)
    for row in payload.get("data", []):
        slug = row.get("model_permaslug")
        if not slug or slug == "other":
            continue
        try:
            totals[slug] += int(row.get("total_tokens", 0))
        except (TypeError, ValueError):
            continue
    models = [{"model": slug, "total_tokens": str(tokens)} for slug, tokens in totals.items()]
    models.sort(key=lambda x: int(x["total_tokens"]), reverse=True)
    for i, item in enumerate(models, start=1):
        item["rank"] = i
    return models[:30], payload.get("meta", {}).get("as_of"), start.isoformat(), today.isoformat()

def main():
    now = datetime.now(timezone.utc)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    previous = {}
    if OUT.exists():
        try:
            previous = json.loads(OUT.read_text(encoding="utf-8"))
        except Exception:
            previous = {}

    csv_bytes, csv_headers = fetch(ECI_CSV_URL)
    try:
        page_bytes, _ = fetch(ECI_PAGE_URL)
        source_updated = extract_source_date(page_bytes.decode("utf-8", errors="replace"), csv_headers)
    except Exception:
        source_updated = csv_headers.get("Last-Modified") or previous.get("source_updated_at") or "Epoch AI 未提供单独更新时间"

    models = parse_eci_csv(csv_bytes)
    result = {
        "schema_version": 1,
        "status": "ok",
        "provider": "Epoch AI",
        "source_url": ECI_CSV_URL,
        "source_page": ECI_PAGE_URL,
        "source_license": "CC BY",
        "source_updated_at": source_updated,
        "last_checked_at": now.isoformat(timespec="seconds"),
        "model_count": len(models),
        "models": models,
        "heat_provider": "OpenRouter",
        "heat_source_url": "https://openrouter.ai/rankings",
        "heat_status": "not_configured",
        "heat_enabled": False,
        "heat_as_of": None,
        "heat_period": None,
        "heat_models": [],
        "notes": [
            "ECI is a composite capability estimate, not an absolute IQ score.",
            "A scheduled check does not imply that the upstream benchmark data changed.",
            "OpenRouter usage is a separate popularity signal, not a capability score."
        ]
    }

    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if api_key:
        try:
            heat, as_of, start_date, end_date = fetch_openrouter(api_key, now.date())
            result.update({
                "heat_status": "ok",
                "heat_enabled": True,
                "heat_as_of": as_of,
                "heat_period": {"start_date": start_date, "end_date": end_date},
                "heat_models": heat
            })
        except Exception as exc:
            result["heat_status"] = "error"
            result["heat_error"] = "OpenRouter 数据暂时无法读取：" + str(exc)[:240]
            result["heat_models"] = previous.get("heat_models", [])
            result["heat_as_of"] = previous.get("heat_as_of")
            result["heat_period"] = previous.get("heat_period")
    else:
        # Keep the last successfully fetched popularity snapshot if the key is removed later.
        result["heat_models"] = previous.get("heat_models", [])
        result["heat_as_of"] = previous.get("heat_as_of")
        result["heat_period"] = previous.get("heat_period")
        if result["heat_models"]:
            result["heat_status"] = "cached_no_key"

    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Updated {OUT.relative_to(ROOT)} with {len(models)} ECI model records.")
    print(f"Epoch source date: {source_updated}")
    print(f"Last checked: {result['last_checked_at']}")
    print(f"OpenRouter popularity: {result['heat_status']}")

if __name__ == "__main__":
    main()
