#!/usr/bin/env python3
"""Validate the portable documentation and synthetic fixtures using stdlib only."""
from pathlib import Path
import hashlib
import json
import os
import re
import sys
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
errors = []

def require(condition, message):
    if not condition:
        errors.append(message)

# Prune generated/dependency/private directories before traversing a built checkout.
ignored_directories = {"node_modules", ".venv", ".git", ".svelte-kit", "build", ".data", "test-results", "playwright-report", "__pycache__"}
project_files = []
for directory, subdirectories, filenames in os.walk(ROOT):
    subdirectories[:] = [name for name in subdirectories if name not in ignored_directories]
    project_files.extend(Path(directory) / name for name in filenames)
markdown_files = sorted(path for path in project_files if path.suffix == '.md')
for path in markdown_files:
    text = path.read_text(encoding='utf-8')
    fence = None
    for line in text.splitlines():
        match = re.match(r'^\s*(`{3,}|~{3,})(.*)$', line)
        if match:
            marker = match.group(1)
            if fence is None:
                fence = marker
            elif marker[0] == fence[0] and len(marker) >= len(fence) and not match.group(2).strip():
                fence = None
    require(fence is None, f'Unclosed code fence: {path.relative_to(ROOT)}')
    for target in re.findall(r'\[[^\]]*\]\(([^\s)]+)\)', text):
        parts = urlsplit(target.strip('<>'))
        if parts.scheme or parts.netloc or not parts.path:
            continue
        resolved = (path.parent / unquote(parts.path)).resolve()
        require(resolved.is_relative_to(ROOT), f'Nonportable local link: {path.name}: {target}')
        require(resolved.exists(), f'Broken local link: {path.name}: {target}')

for path in project_files:
    if path.suffix != '.json':
        continue
    try:
        json.loads(path.read_text(encoding='utf-8'))
    except (ValueError, UnicodeError) as exc:
        errors.append(f'Invalid JSON: {path.name}: {exc}')

try:
    manifest = json.loads((ROOT / 'examples/corpus-manifest.json').read_text(encoding='utf-8'))
    sources = {source['id']: source for source in manifest['sources']}
    require(len(sources) == len(manifest['sources']), 'Duplicate corpus source ID')
    spans = {}
    for source in sources.values():
        path = (ROOT / 'examples' / source['path']).resolve()
        require(path.is_relative_to(ROOT / 'examples'), f'Unsafe fixture path: {source["path"]}')
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == source['sha256'], f'Hash mismatch: {source["id"]}')
        text = data.decode('utf-8')
        for span in source['spans']:
            require(span['id'] not in spans, f'Duplicate span ID: {span["id"]}')
            require(0 <= span['start_char'] < span['end_char'] <= len(text), f'Invalid range: {span["id"]}')
            require(text[span['start_char']:span['end_char']] == span['quote'], f'Quote mismatch: {span["id"]}')
            spans[span['id']] = (source['id'], span)
    evaluation = json.loads((ROOT / 'examples/evaluation-cases.json').read_text(encoding='utf-8'))
    ids = set()
    for case in evaluation['cases']:
        require(case['id'] not in ids, f'Duplicate case ID: {case["id"]}')
        ids.add(case['id'])
        require(bool(case['expected_span_ids']) == case['answerable'], f'Answerability/evidence mismatch: {case["id"]}')
        for sid in case['scope_source_ids'] + case['expected_source_ids'] + case['forbidden_source_ids']:
            require(sid in sources, f'Unknown source in {case["id"]}: {sid}')
        for sid in case['expected_source_ids']:
            require(sources[sid]['workspace_id'] == case['workspace_id'], f'Out-of-workspace gold result: {case["id"]}')
            require(not case['scope_source_ids'] or sid in case['scope_source_ids'], f'Out-of-scope gold result: {case["id"]}')
            require(sid not in case['forbidden_source_ids'], f'Forbidden gold result: {case["id"]}')
        for span_id in case['expected_span_ids']:
            require(span_id in spans, f'Unknown span in {case["id"]}: {span_id}')
            if span_id in spans:
                require(spans[span_id][0] in case['expected_source_ids'], f'Gold span/source mismatch: {case["id"]}')
    answer = json.loads((ROOT / 'examples/answer-example.json').read_text(encoding='utf-8'))
    evidence_ids = set()
    for evidence in answer['evidence']:
        require(evidence['evidence_id'] not in evidence_ids, 'Duplicate answer evidence ID')
        evidence_ids.add(evidence['evidence_id'])
        sid, span = spans[evidence['span_id']]
        require(sid == evidence['source_id'], 'Answer source mismatch')
        require(sources[sid]['workspace_id'] == answer['workspace_id'], 'Answer workspace mismatch')
        require(sources[sid]['generation_id'] == evidence['generation_id'], 'Answer generation mismatch')
        require(evidence['quote'] == span['quote'], 'Answer quotation mismatch')
        require(evidence['locator'] == {k: span[k] for k in ('start_char', 'end_char')}, 'Answer locator mismatch')
    for claim in answer['claims']:
        require(bool(claim['evidence_ids']) and set(claim['evidence_ids']) <= evidence_ids, 'Invalid claim evidence reference')
except (OSError, ValueError, KeyError, TypeError) as exc:
    errors.append(f'Fixture validation error: {exc}')

if errors:
    for error in errors:
        print(f'FAIL: {error}', file=sys.stderr)
    sys.exit(1)

print(f'PASS: {len(markdown_files)} Markdown files; local links and code fences valid.')
print(f'PASS: {len(sources)} synthetic sources, {len(spans)} exact spans, {len(evaluation["cases"])} gold cases, and answer references valid.')
print('No application tests or retrieval evaluations were executed by this validator.')
