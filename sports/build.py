#!/usr/bin/env python3
"""Build the tournament HTML and catalog from the repository's records."""
import argparse
import base64
from datetime import date
import hashlib
import html
from pathlib import Path
import re
from posixpath import relpath
import sys
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sports.compiler import compile_record
from sports.core.bracketkit import load, render
from sports.core.team_board import render_team
from sports.core.team_bracket import compile_team_record
from sports.core.teams import validate_entry_teams
from sports.legacy import KINDS, render_record

INDEX = 'docs/sports/index.html'
OLD_INDEX = 'docs/2026/11/20261104-1042-sports-brackets/index.html'


def parse_event_dates(record):
    if 'event_dates' not in record:
        return None, None, None
    values = record['event_dates']
    if (not isinstance(values, dict) or not {'start', 'end'} <= values.keys()
            or values.keys() - {'start', 'end', 'snapshot'}):
        raise ValueError('event_dates needs start and end, with an optional snapshot')

    def read(key):
        value = values[key]
        if type(value) is date:  # YAML may resolve a plain scalar to a date.
            return value
        if not isinstance(value, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
            raise ValueError(f'event_dates.{key} must be YYYY-MM-DD')
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f'invalid event_dates.{key}: {value}') from exc

    start, end = read('start'), read('end')
    if end < start:
        raise ValueError('event_dates.end precedes start')
    return start, end, read('snapshot') if 'snapshot' in values else None


def catalog_date(value, *, year=True):
    prefix = f'{value.year}年' if year else ''
    return f'<time datetime="{value.isoformat()}">{prefix}{value.month}月{value.day}日</time>'


def catalog_item(target, title, start, end, snapshot, parent):
    dates = ''
    if start is not None:
        span = catalog_date(start)
        if start != end:
            span += '–' + catalog_date(end, year=end.year != start.year)
        dates = f'<span class="event-date">{span}</span>'
        if snapshot is not None:
            dates += f'<span class="snapshot-date">快照 {catalog_date(snapshot)}</span>'
    return f'<li><a href="{quote(relpath(target, parent))}">{title}{dates}</a></li>'


def render_catalog(template, links, parent):
    links.sort(key=lambda link: (link[2] is not None, link[2] or date.min, link[4] or date.min), reverse=True)
    groups = {}
    for link in links:
        start = link[2]
        year = start.year if start else None
        groups.setdefault(year, []).append(catalog_item(*link, parent))

    sections = []
    for year, items in groups.items():
        label = f'{year} 年' if year else '日期未定'
        attr = f' data-year="{year}"' if year else (' open' if len(groups) == 1 else '')
        rows = '\n'.join(items)
        sections.append(
            f'<details{attr}>\n<summary>{label} <span>{len(items)} 条</span></summary>\n'
            f'<ul>\n{rows}\n</ul>\n</details>'
        )

    # Allow only the fixed initializer, never script content from event records.
    script = template.split('<script>')[1].split('</script>')[0]
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    return template.replace('{{script_hash}}', digest).replace('{{events}}', '\n'.join(sections))


def output_path(root, value):
    if not isinstance(value, str):
        raise ValueError('unsafe output')
    target = (root / value).resolve()
    docs = root / 'docs'
    if (not target.is_relative_to(docs) or target.suffix != '.html'
            or target in {root / INDEX, root / OLD_INDEX, docs / 'index.html'}):
        raise ValueError('unsafe output')
    return target


def series_meta(value):
    if (not isinstance(value, dict) or value.keys() != {'id', 'label', 'order'}
            or not isinstance(value['id'], str) or not value['id'].strip()
            or not isinstance(value['label'], str) or not value['label'].strip()
            or type(value['order']) is not int or value['order'] < 1):
        raise ValueError('page_series needs an id, label and positive order')
    return value


def redirect_page(url):
    safe = html.escape(url, quote=True)
    return ('<!doctype html>\n<html lang="zh-CN"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<meta http-equiv="refresh" content="0; url={safe}">'
            f'<link rel="canonical" href="{html.escape(url.split("#", 1)[0], quote=True)}">'
            '<title>赛事签表已合并</title>'
            f'<p>本页已合并。<a href="{safe}">打开合并后的签表</a></p></html>\n')


def catalog_redirect(index, old_index):
    # GitHub Pages serves directory indexes; file: URLs need the filename.
    directory = relpath(index.parent, old_index.parent) + '/'
    return f'''<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>赛事签表已迁移</title>
<link rel="canonical" href="{directory}">
<script>if (location.protocol === 'file:') location.replace('{directory}index.html');</script>
<meta http-equiv="refresh" content="0; url={directory}">
<p>赛事签表已迁移。<a href="{directory}">前往赛事签表</a></p>
</html>
'''


def build(check=False, root=ROOT):
    root = root.resolve()
    docs = root / 'docs'
    index = root / INDEX
    pending = {}
    pages = {}
    aliases = {}
    series = {}
    record_ids = set()
    links = []
    backlinks = []
    for source in sorted((root / 'sports/data').iterdir()):
        if source.suffix.lower() not in {'.json', '.yaml', '.yml'}:
            continue
        try:
            record = load(source)
            start, end, snapshot = parse_event_dates(record)
            target = output_path(root, record['output'])
            if target in pages or target in aliases or record['id'] in record_ids:
                raise ValueError('duplicate output or record ID')
            record_ids.add(record['id'])
            group = series_meta(record.pop('page_series')) if 'page_series' in record else None
            old_paths = record.pop('redirects', {})
            model, renderer, page = None, None, None
            if record['kind'] in ('bracket-v1', 'team-bracket-v1'):
                if record['kind'] == 'bracket-v1':
                    model = compile_record(record, root)
                    validate_entry_teams(model['entries'], allow_empty=record['id'] == 'debug-fictional-nebula-cup-2026')
                    renderer = render
                else:
                    model = compile_team_record(record)
                    renderer = render_team
                backlink = model['event'].setdefault('back_link', relpath(index, target.parent))
                backlinks.append((target, (target.parent / backlink).resolve()))
            elif record['kind'] in KINDS:
                if group or old_paths:
                    raise ValueError('page_series and redirects require a bracket')
                page = render_record(record, root, index)
            else:
                raise ValueError('unknown adapter')
            if group:
                siblings = series.setdefault(group['id'], {})
                if group['order'] in siblings or any(label == group['label'] for _, label in siblings.values()):
                    raise ValueError('duplicate page_series order or label')
                siblings[group['order']] = (target, group['label'])
            if not isinstance(old_paths, dict):
                raise ValueError('redirects must map old HTML paths to draw IDs')
            for value, draw in old_paths.items():
                old_target = output_path(root, value)
                if old_target in pages or old_target in aliases or old_target == target:
                    raise ValueError('duplicate output or redirect')
                if record['kind'] != 'bracket-v1' or not isinstance(draw, str) or not any(
                        row['id'] == draw for row in model['draws']):
                    raise ValueError('redirect must target a draw in the new bracket')
                aliases[old_target] = quote(relpath(target, old_target.parent)) + '#draw-' + quote(draw)
            pages[target] = (model, renderer, page, group, start, end, snapshot)
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f'{source.name}: {exc}') from exc

    for target, (model, renderer, page, group, start, end, snapshot) in pages.items():
        if group:
            model['page_navigation'] = [
                {'label': label, 'href': quote(relpath(sibling, target.parent)), 'current': sibling == target}
                for _, (sibling, label) in sorted(series[group['id']].items())
            ]
        if renderer:
            page = renderer(model)
        title = re.search(r'<title>(.*?)</title>', page, re.DOTALL)
        if not title:
            raise ValueError(f'{target.relative_to(root)}: generated page needs a title')
        links.append((target, html.escape(html.unescape(title[1].strip())), start, end, snapshot))
        pending[target] = page
    pending.update({target: redirect_page(url) for target, url in aliases.items()})
    for target, backlink in backlinks:
        if (not backlink.is_relative_to(docs) or backlink == target or
                (backlink not in pending and backlink != index and not backlink.is_file())):
            raise ValueError(f'{target.relative_to(root)}: invalid return link {backlink}')
    template = (root / 'sports/templates/index.html').read_text(encoding='utf-8')
    pending[index] = render_catalog(template, links, index.parent)
    pending[root / OLD_INDEX] = catalog_redirect(index, root / OLD_INDEX)
    # Compile every record and validate navigation before touching the output files.
    for target, page in pending.items():
        if check:
            if not target.is_file() or target.read_text(encoding='utf-8') != page:
                raise ValueError(f'generated output stale: {target.relative_to(root)}')
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(page, encoding='utf-8')
    print(f'Validated {len(links)} tournament pages and their index')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    try:
        build(args.check)
    except ValueError as exc:
        parser.exit(1, f'{exc}\n')
