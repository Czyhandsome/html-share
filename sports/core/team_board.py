"""Render the compiled team bracket as a single offline HTML document."""

from collections import Counter, defaultdict
from datetime import datetime
from html import escape
from itertools import combinations, groupby
from zoneinfo import ZoneInfo
import re

from .board import TEMPLATES, page_navigation, source_link
from .board_layout import plan_board, section_for
from .teams import flag_license, team_assets, team_codes

# Match the centers of the two fixed-height player rows in team-style.css.
TEAM_SLOT_PORTS = (20, 44)

STATUS = {
    'scheduled': '待赛', 'live': '进行中', 'completed': '已完赛',
    'walkover': '弃权', 'bye': '轮空', 'retired': '退赛',
    'unverified': '明细待核实', 'not_played': '未进行',
}


def _links(verification, sources):
    return ' · '.join(source_link(sources[key])
                      for key in (verification or {}).get('source_ids', []))


def _score(score):
    return '–'.join(str(value) for value in score) if score is not None else '—'


def _team_row(team, assets, *, score=None, winner=False, show_score=True):
    code = next(iter(team['teams']), '')
    marker = ''
    if code in assets['flags']:
        flag = escape(assets['flags'][code])
        name = escape(assets['countries'][code])
        marker = f'<img class="flag" src="{flag}" alt="{name}代表队旗帜">'
    elif code:
        marker = f'<span class="team-badge neutral">{escape(assets["countries"][code])}</span>'
    badge = '<span class="team-badge">中国</span>' if code == 'CHN' else ''
    points = f'<b class="score">{score if score is not None else "—"}</b>' if show_score else ''
    state = ' winner' if winner else ''
    return f'<span class="player{state}">{marker}<span class="name">{escape(team["name"])}</span>{badge}{points}</span>'


def _slot_name(slot, ties, groups):
    for kind, label in (('winner', '胜者'), ('loser', '负者')):
        if kind in slot:
            feeder = ties[slot[kind]]
            return f'{feeder["round"]}第 {feeder["number"]} 场{label}'
    if 'group_rank' in slot:
        group, rank = slot['group_rank']
        return f'{groups[group]["name"]}第 {rank} 名'
    return slot.get('tbd', '轮空' if 'bye' in slot else '晋级席位待定')


def _rubber(match, team_ids, roster, sources):
    label = escape(match['name'])
    kind = '单打' if match['kind'] == 'singles' else '双打'
    lineup = match.get('lineup') or [[], []]
    sides = [
        '／'.join(roster[team].get(athlete, athlete) for athlete in players) if players else '阵容待核实'
        for team, players in zip(team_ids, lineup)
    ]
    state = STATUS[match['status']]
    if match['status'] == 'not_played':
        sides = ['—', '—']
    lines = []
    if match.get('games'):
        lines.append('<p class="games">逐局比分 ' +
                     ' · '.join(_score(game) for game in match['games']) + '</p>')
    if match.get('in_progress_game') is not None:
        lines.append('<p class="games">未完局 ' + _score(match['in_progress_game']) + '</p>')
    if match.get('reason'):
        lines.append(f'<p>{escape(match["reason"])}</p>')
    links = _links(match.get('verification'), sources)
    if links:
        lines.append(f'<p class="evidence">{links}</p>')
    teams = ''.join(
        f'<span class="lineup-side{" winner" if match["winner"] == index else ""}">{escape(name)}</span>'
        for index, name in enumerate(sides)
    )
    return (f'<li class="rubber" data-position="{match["position"]}" data-status="{match["status"]}">'
            f'<h3>{label}<small>{kind} · {state}</small></h3>'
            f'<div class="lineup">{teams}<b class="rubber-score">{_score(match["score"])}</b></div>'
            f'{"".join(lines)}</li>')


def _tie_status(tie):
    if tie['status'] in ('scheduled', 'live') and tie.get('blocker'):
        return '赛果待核实'
    return STATUS[tie['status']]


def _link_to(target, label, **data):
    attrs = ''.join(f' data-{name.replace("_", "-")}="{escape(str(value))}"' for name, value in data.items())
    return f'<a href="#{target}"{attrs}>{escape(label)}</a>'


def _result_link(source, destination, slot, direction, target, stages, kind):
    stage = stages[target['stage']]['name']
    round_name = target['round']
    scope = stage if stage == round_name else f'{stage} · {round_name}'
    label = f'{scope} · 第 {target["number"]} 场'
    return _link_to(target['dom'], label, origin_kind=kind, direction=direction,
                    advance_from=source, advance_to=destination, advance_slot=slot)


def _advancement(ties, stages, groups, qualifications, drawn):
    links = defaultdict(list)
    for tie in ties.values():
        ident = tie['id']
        for index, slot in enumerate(tie['slots']):
            side = ('上方签位', '下方签位')[index]
            kind, value = next(iter(slot.items()))
            if kind in ('winner', 'loser'):
                feeder = value
                if (feeder, ident, index) not in drawn:
                    source = _result_link(feeder, ident, index, 'source', ties[feeder], stages, kind)
                    destination = _result_link(feeder, ident, index, 'destination', tie, stages, kind)
                    label = '胜者' if kind == 'winner' else '负者'
                    outcome = '负者 · ' if kind == 'loser' else ''
                    links[ident].append(f'<li>{side}来源 · {outcome}{source}</li>')
                    links[feeder].append(f'<li>{label}进入{side} · {destination}</li>')
            elif 'group_rank' in slot:
                group_id, rank = slot['group_rank']
                group = groups[group_id]
                target = f'{group["dom"]}-rank-{rank}' if group.get('standings') else f'{group["dom"]}-summary'
                state = '' if group.get('standings') else '（排名待核实）'
                label = f'{group["name"]}第 {rank} 名{state}'
                origin = _link_to(target, label, origin_kind='group_rank', slot_index=index)
                links[ident].append(f'<li>{side}来源 · {origin}</li>')
            elif 'qualified' in slot:
                nomination = qualifications[slot['qualified']]
                origin = _link_to(nomination['dom'], nomination['label'], origin_kind='qualified', slot_index=index)
                links[ident].append(f'<li>{side}来源 · {origin}</li>')
    return links


def _tie_details(tie, pairing, roster, groups, qualifications, sources, zone, venue_zone, advancement):
    unit = ' 局' if tie.get('count_games') and tie['score'] is not None else ''
    parts = [f'<p class="tie-result">{_tie_status(tie)} · <strong>{_score(tie["score"])}{unit}</strong></p>']
    if tie.get('blocker'):
        parts.append(f'<p class="partial">{escape(tie["blocker"])}</p>')
    if tie.get('completed_date'):
        date = escape(tie['completed_date'])
        parts.append(f'<p>完赛日期 <time datetime="{date}">{date}</time></p>')
    if tie['summary_only']:
        missing = [escape(match['name']) for match in tie['matches'] if match['status'] == 'unverified']
        gap = '、'.join(missing)
        parts.append(f'<p class="partial">官方总比分已核实。待补单场明细为{gap}。</p>')
    if tie.get('scheduled_at'):
        instant = datetime.fromisoformat(tie['scheduled_at'])
        display = instant.astimezone(zone).strftime('%m/%d %H:%M %Z')
        venue = instant.astimezone(venue_zone).strftime('%m/%d %H:%M %Z')
        parts.append(f'<p>计划开赛 <time datetime="{escape(tie["scheduled_at"])}">{display}</time> · 当地 {venue}</p>')
    if 'court' in tie:
        parts.append(f'<p>{tie["court"]} 号台</p>')
    official = tie.get('official_result') or {}
    if official.get('reason'):
        parts.append(f'<p>{escape(official["reason"])}</p>')
    links = _links(official.get('verification'), sources)
    if links:
        parts.append(f'<p class="evidence">团体赛果 · {links}</p>')
    bye_links = _links(tie.get('bye_verification'), sources)
    if bye_links:
        parts.append(f'<p class="evidence">轮空依据 · {bye_links}</p>')
    schedule_links = _links(tie.get('schedule_verification'), sources)
    if schedule_links:
        parts.append(f'<p class="evidence">赛程 · {schedule_links}</p>')
    for slot in tie['slots']:
        if 'qualified' in slot:
            qualification = qualifications[slot['qualified']]
            parts.append(f'<p class="evidence">{escape(qualification["label"])} · '
                         f'{_links(qualification["verification"], sources)}</p>')
        elif 'group_rank' in slot:
            group = groups[slot['group_rank'][0]]
            if group.get('standings'):
                parts.append(f'<p class="evidence">{escape(group["name"])}正式排名 · '
                             f'{_links(group["standings"]["verification"], sources)}</p>')
    if advancement:
        parts.append(f'<ul class="advancement" aria-label="晋级签位">{"".join(advancement)}</ul>')
    matches = ''.join(_rubber(match, tie['teams'], roster, sources) for match in tie['matches'])
    if matches:
        parts.append(f'<ol class="rubbers" aria-label="单场明细">{matches}</ol>')
    return (f'<template id="{tie["dom"]}-detail"><h2 id="tie-heading">{escape(pairing)}</h2>'
            f'{"".join(parts)}</template>')


def _tie_card(tie, teams, ties, groups, assets, zone):
    sides = [
        teams[ident] if ident else {'name': _slot_name(slot, ties, groups), 'teams': ()}
        for ident, slot in zip(tie['teams'], tie['slots'])
    ]
    pairing = ' 对 '.join(team['name'] for team in sides)
    china = any('CHN' in team['teams'] for team in sides)
    marker = ' contains-cn' if china else ' known-no-cn' if all(team['teams'] for team in sides) else ''
    scores = tie['score'] or [None, None]
    rows = ''.join(_team_row(team, assets, score=scores[index], winner=bool(ident and ident == tie['winner']))
                   for index, (team, ident) in enumerate(zip(sides, tie['teams'])))
    label = _tie_status(tie)
    if tie['summary_only']:
        label += ' · 明细待补'
    time = tie.get('scheduled_at')
    time_text = tie.get('completed_date', '')[5:].replace('-', '/')
    if not time_text and time:
        time_text = datetime.fromisoformat(time).astimezone(zone).strftime('%m/%d %H:%M')
    if 'court' in tie:
        time_text = ' · '.join(filter(None, (time_text, f'{tie["court"]} 号台')))
    position = ''
    if 'box' in tie:
        x, y, width, _ = tie['box']
        position = f' style="left:{x:g}px;top:{y:g}px;width:{width:g}px"'
    group_teams = ''
    if 'group' in tie:
        first, second = tie['teams']
        group_teams = f' data-team-a="{escape(first)}" data-team-b="{escape(second)}"'
    card = (f'<button type="button" class="tie-card{marker}" data-team-tie="{escape(tie["id"])}"'
            f' id="{tie["dom"]}" data-detail="{tie["dom"]}-detail" aria-haspopup="dialog"'
            f' aria-label="{escape(tie["round"] + " · " + pairing + " · " + _score(tie["score"]) + " · " + label)}"'
            f'{group_teams}{position}>{rows}<span class="tie-meta"><span>{time_text}</span><span>{label}</span></span></button>')
    return card, pairing


def _round_heading(column, boxes):
    label = escape(' / '.join(column['labels']))
    width = boxes[column['ids'][0]][2]
    return f'<span style="left:{column["x"]:g}px;width:{width:g}px" title="{label}">{label}</span>'


def _knockout(ties, cards, plan):
    if not ties:
        return '<p class="pending">对阵待核实</p>'
    by_id = {tie['id']: tie for tie in ties}
    if plan['fallback']:
        rounds = ''.join(
            f'<section><h3>{escape(" / ".join(column["labels"]))}</h3>'
            f'<div class="group-ties">{cards(by_id[ident] for ident in column["ids"])}</div></section>'
            for column in plan['columns']
        )
        return f'<div class="round-list">{rounds}</div>'
    width, height = plan['width'], plan['height']
    columns = ''.join(_round_heading(column, plan['boxes']) for column in plan['columns'])
    wires = ''.join(
        f'<path data-from="{escape(path["from"])}" data-to="{escape(path["to"])}" data-slot="{path["slot"]}"'
        f' d="{path["d"]}"/>' for path in plan['paths']
    )
    return (f'<div class="board-scroll" tabindex="0" aria-label="横向滚动查看淘汰赛签表">'
            f'<div class="board-width" style="width:{width:g}px"><div class="rounds">{columns}</div>'
            f'<div class="board" style="height:{height:g}px">'
            f'<svg class="wires" viewBox="0 0 {width:g} {height:g}" aria-hidden="true">{wires}</svg>'
            f'{cards(by_id[ident] for column in plan["columns"] for ident in column["ids"])}</div></div></div>')


def _provisional_ranks(team_ids, wins, losses, meetings):
    by_record = defaultdict(list)
    for ident in team_ids:
        by_record[-wins[ident], losses[ident]].append(ident)

    ranked = []
    for record in sorted(by_record):
        tied = by_record[record]
        head_to_head = Counter(meetings.get(frozenset(pair)) for pair in combinations(tied, 2))
        # Compare the tied teams only if they have all played each other.
        if None in head_to_head:
            head_to_head.clear()
        ordered = sorted(tied, key=head_to_head.__getitem__, reverse=True)
        for _, equal in groupby(ordered, key=head_to_head.__getitem__):
            rank = len(ranked) + 1
            ranked.extend((rank, ident) for ident in equal)
    return ranked


def _group(group, ties, cards, teams, sources, assets):
    wins, losses, meetings = Counter(), Counter(), {}
    for tie in ties:
        winner = tie['winner']
        if winner is not None:
            first, second = tie['teams']
            loser = second if winner == first else first
            wins[winner] += 1
            losses[loser] += 1
            meetings[frozenset((first, second))] = winner

    standings = group.get('standings')
    if standings:
        positions = list(enumerate(standings['order'], 1))
        label = '官方排名'
    elif meetings:
        positions = _provisional_ranks(group['teams'], wins, losses, meetings)
        label = '按已确认赛果暂排'
    else:
        positions = [('—', ident) for ident in group['teams']]
        label = '暂无已确认赛果'

    cards_id = f'{group["dom"]}-ties'
    rows = ''.join(
        f'<tr id="{group["dom"]}-rank-{index}" tabindex="-1"><td>{rank}</td>'
        f'<td><button type="button" class="group-team-filter" data-filter-team="{escape(ident)}"'
        f' aria-label="筛选{escape(teams[ident]["name"])}的比赛" aria-pressed="false" aria-controls="{cards_id}">'
        f'{_team_row(teams[ident], assets, show_score=False)}</button></td>'
        f'<td class="group-record">{wins[ident]} 胜 {losses[ident]} 负</td></tr>'
        for index, (rank, ident) in enumerate(positions, 1)
    )
    ranking = _links(standings['verification'], sources) if standings else ''
    heading = '名次' if standings else '暂列'
    return (f'<details class="group" data-group="{escape(group["id"])}">'
            f'<summary id="{group["dom"]}-summary">{escape(group["name"])}'
            f'<small>{label} · {len(ties)} 场</small></summary>'
            f'<table aria-label="{escape(group["name"] + "排名")}"><thead><tr><th scope="col">{heading}</th>'
            f'<th scope="col">代表队</th><th scope="col" class="group-record">战绩</th>'
            f'</tr></thead><tbody>{rows}</tbody></table>'
            f'<p class="evidence">{ranking}</p><p class="group-filter-status" aria-live="polite"></p>'
            f'<div class="group-ties" id="{cards_id}">{cards(ties)}</div></details>')


def _qualification_list(items, teams, sources):
    if not items:
        return ''
    rows = ''.join(
        f'<li id="{item["dom"]}" tabindex="-1"><strong>{escape(teams[item["team"]]["name"])}'
        f'</strong> · {escape(item["label"])}'
        f' <span class="evidence">{_links(item["verification"], sources)}</span></li>'
        for item in items
    )
    return f'<details class="qualifications"><summary>官方晋级名单</summary><ul>{rows}</ul></details>'


def render_team(model):
    event = model['event']
    zone, venue_zone = ZoneInfo(event['timezone']), ZoneInfo(event['venue_timezone'])
    sources = {source['id']: source for source in model['sources']}
    teams = {team['id']: dict(team, teams=team_codes(team['team'])) for team in model['teams']}
    assets = team_assets(code for team in teams.values() for code in team['teams'])
    for team in teams.values():
        if not team.get('name'):
            team['name'] = assets['countries'][team['teams'][0]]
    roster = {ident: {player['id']: player['name'] for player in team['players']}
              for ident, team in teams.items()}
    stages = {stage['id']: stage for stage in model['stages']}
    groups = {group['id']: dict(group, dom=f'team-group-{index}')
              for index, group in enumerate(model['groups'])}
    qualifications = {item['id']: dict(item, dom=f'team-qualification-{index}')
                      for index, item in enumerate(model['qualifications'])}
    stage_qualifications = defaultdict(list)
    for item in qualifications.values():
        stage_qualifications[item['stage']].append(item)
    ties = {}
    by_stage, by_group = defaultdict(list), defaultdict(list)
    for index, raw in enumerate(model['ties']):
        batch = by_stage[raw['stage']]
        count_games = stages[raw['stage']]['mode'] == 'first_to_eight_games'
        tie = dict(raw, dom=f'tie-{index}', number=len(batch) + 1, count_games=count_games)
        ties[tie['id']] = tie
        batch.append(tie)
        if tie.get('group'):
            by_group[tie['group']].append(tie)

    plans = {}
    drawn = set()
    layout = model.get('layout', {})
    for ident, stage in stages.items():
        if stage['kind'] == 'knockout':
            plan = plan_board(
                by_stage[ident], explicit_columns=layout.get(ident, {}).get('rounds'),
                qualification=section_for(stage['name']) == 'qualification',
                context=f'{event["name"]} · {ident}', ports=TEAM_SLOT_PORTS,
            )
            plans[ident] = plan
            for tie_id, box in plan['boxes'].items():
                ties[tie_id]['box'] = box
            drawn.update((path['from'], path['to'], path['slot']) for path in plan['paths'])
    advancement = _advancement(ties, stages, groups, qualifications, drawn)

    detail_templates = []

    def cards(items):
        output = []
        for tie in items:
            card, pairing = _tie_card(tie, teams, ties, groups, assets, zone)
            output.append(card)
            detail_templates.append(
                _tie_details(tie, pairing, roster, groups, qualifications, sources, zone, venue_zone,
                             advancement[tie["id"]])
            )
        return ''.join(output)

    tabs, panels = [], []
    for index, draw in enumerate(model['draws']):
        tabs.append(f'<button type="button" id="team-tab-{index}" role="tab"'
                    f' aria-controls="team-draw-{index}" aria-selected="{str(not index).lower()}"'
                    f' tabindex="{0 if not index else -1}">{escape(draw["name"])}</button>')
        sections = []
        for stage in (item for item in model['stages'] if item['draw'] == draw['id']):
            ident = stage['id']
            if stage['kind'] == 'group':
                body = ''.join(_group(group, by_group[group['id']], cards, teams, sources, assets)
                               for group in groups.values() if group['stage'] == ident)
            else:
                body = _knockout(by_stage[ident], cards, plans[ident])
            qualifying = _qualification_list(stage_qualifications[ident], teams, sources)
            heading = f'<h2>{escape(stage["name"])}</h2>'
            if section_for(stage['name']) == 'qualification':
                sections.append(f'<details class="stage team-preliminaries" data-stage="{escape(ident)}">'
                                f'<summary>{heading}</summary>{qualifying}{body}</details>')
            else:
                sections.append(f'<section class="stage" data-stage="{escape(ident)}">'
                                f'{heading}{qualifying}{body}</section>')
        hidden = ' hidden' if index else ''
        panels.append(f'<div id="team-draw-{index}" role="tabpanel" aria-labelledby="team-tab-{index}"'
                      f'{hidden}>{"".join(sections)}</div>')
    stamp = datetime.fromisoformat(event['snapshot_at']).astimezone(zone).strftime('%Y-%m-%d %H:%M')
    time_label = '北京时间' if event['timezone'] == 'Asia/Shanghai' else event['timezone']
    notices = ''.join(f'<p>{escape(note)}</p>' for note in model.get('notices', []))
    evidence = ' · '.join(source_link(item) for item in sources.values())
    values = {
        'title': escape(event['name']),
        'back_link': escape(event.get('back_link', 'index.html')),
        'page_navigation': page_navigation(model),
        'snapshot': f'赛况快照 · {escape(time_label)} {stamp}',
        'tabs': ''.join(tabs),
        'panels': ''.join(panels),
        'details': ''.join(detail_templates),
        'sources': f'{notices}<p>{evidence}</p>',
        'styles': (TEMPLATES / 'team-style.css').read_text(encoding='utf-8'),
        'interaction': (TEMPLATES / 'team-interaction.js').read_text(encoding='utf-8'),
        'flag_credit': f'<!-- Vendored flag-icons SVG license\n{flag_license().strip()}\n-->' if assets['flags'] else '',
    }
    template = (TEMPLATES / 'team-bracket.html').read_text(encoding='utf-8')
    return re.sub(r'\{\{(\w+)\}\}', lambda token: values[token[1]], template)
