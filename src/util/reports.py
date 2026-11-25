"""Recap report data + Discord-flavoured text rendering (no Dash imports).

``build_report`` computes plain, JSON-serializable data for a date window;
``render_messages`` turns it into the starting-draft Discord messages the admin
reports page lets a human edit before posting. The award helpers here are also
used by the public home page so the two can't drift apart.
"""
from __future__ import annotations

import datetime
from collections import Counter, defaultdict
from typing import Callable, Dict, List, Optional, Sequence

import util.leaderboard
import util.seasons

# Minimum badges a trainer needs to be ranked in the diversity / avg-points awards.
EXTRAS_MIN_BADGES = 3

DISCORD_LIMIT = 2000
MESSAGE_DELIMITER = '-----'

# Section ids -> checklist labels (order is render order).
BASE_SECTIONS = [
    ('numbers', 'By the numbers'),
    ('trainers', 'Top trainers'),
    ('decks', 'Top decks'),
    ('standings', 'Season standings'),
]
AWARD_SECTIONS = [
    ('most_unique_decks', 'Most Unique Decks'),
    ('most_points_trainer', 'Most Points (trainer)'),
    ('most_unique_trainers', 'Most Unique Trainers (deck)'),
    ('most_points_deck', 'Most Points (deck)'),
    ('locked_in', 'Locked In'),
    ('tier_collector', 'Tier Collector'),
    ('deck_nomad', 'Deck Nomad / Ride or Die'),
    ('regional_raider', 'Regional Raider / Local Legend'),
]
DEFAULT_SECTIONS = ['numbers', 'trainers', 'decks', 'standings']

_RANK_EMOJI = {1: ':crown:', 2: ':trophy:', 3: ':medal:'}


# ---------------------------------------------------------------------------
# Award helpers (shared with pages/home.py)
# ---------------------------------------------------------------------------
def _label(value):
    return util.leaderboard.normalize_value(value)


def most_unique(badges, primary_key, secondary_key):
    """Return ``(primary, count)`` for the items with the most unique secondary values."""
    uniques = defaultdict(set)
    for b in badges:
        primary = _label(b.get(primary_key))
        secondary = _label(b.get(secondary_key))
        if not primary or not secondary:
            continue
        uniques[primary].add(secondary)
    if not uniques:
        return []
    counts = [(p, len(s)) for p, s in uniques.items()]
    max_count = max(c for _, c in counts)
    return [(p, c) for p, c in counts if c == max_count]


def locked_in_players(badges, threshold=4):
    """Return player/deck pairs that earned at least threshold badges on one deck."""
    badges_by_player_deck = Counter()
    deck_names = {}
    for b in badges:
        trainer = b.get('trainer')
        deck = b.get('deck')
        if not trainer or not deck:
            continue
        if isinstance(deck, dict):
            deck_id = deck.get('id') or deck.get('name')
            deck_name = deck.get('name') or deck_id
        else:
            deck_id = deck
            deck_name = deck
        if not deck_id:
            continue
        badges_by_player_deck[(trainer, deck_id)] += 1
        deck_names[deck_id] = deck_name

    locked_in_pairs = [
        (trainer, deck_id, deck_names.get(deck_id, deck_id), count)
        for (trainer, deck_id), count in badges_by_player_deck.items()
        if count >= threshold
    ]
    return sorted(locked_in_pairs, key=lambda item: (-item[3], item[0], item[2]))


def players_with_badges_across_tiers(badges, threshold=4):
    """Return players who earned badges across at least `threshold` distinct tiers."""
    tiers_by_player = defaultdict(set)
    for b in badges:
        trainer = b.get('trainer')
        tier = (b.get('tier') or '').strip().title()
        if not trainer or not tier:
            continue
        tiers_by_player[trainer].add(tier)

    qualified = [
        (trainer, len(tiers))
        for trainer, tiers in tiers_by_player.items()
        if len(tiers) >= threshold
    ]
    return sorted(qualified, key=lambda item: (-item[1], item[0]))


def extras_rankings(badges, min_badges=EXTRAS_MIN_BADGES):
    """Return ``(diversity_sorted, avg_sorted)`` -- ``[(trainer, score)]`` best first.

    Only trainers with at least ``min_badges`` are ranked.
    """
    count_map = {name: count for name, count, _ in util.leaderboard.weighted_leaderboard(badges, 'trainer')}
    extras = util.leaderboard.trainer_extras(badges)
    diversity = sorted(
        [(t, div) for t, (_, div) in extras.items() if count_map.get(t, 0) >= min_badges],
        key=lambda x: x[1], reverse=True,
    )
    avg = sorted(
        [(t, a) for t, (a, _) in extras.items() if count_map.get(t, 0) >= min_badges],
        key=lambda x: x[1], reverse=True,
    )
    return diversity, avg


# ---------------------------------------------------------------------------
# Period helpers
# ---------------------------------------------------------------------------
def season_for_date(date: datetime.date):
    """Return the configured season key whose bounds contain ``date`` (else OVERALL)."""
    for key in util.seasons.available_seasons():
        start, end = util.seasons.season_bounds(key)
        if start <= date < end:
            return key
    return util.seasons.OVERALL


def month_bounds(year: int, month: int):
    start = datetime.date(year, month, 1)
    end = datetime.date(year + (month == 12), month % 12 + 1, 1)
    return start, end


def month_options() -> List[dict]:
    """Dropdown options (newest first) for every month between the first and last badge."""
    dates = [b['date'] for b in util.seasons.read_badges(util.seasons.OVERALL) if b.get('date')]
    if not dates:
        return []
    first, last = min(dates), max(dates)
    out = []
    y, m = last.year, last.month
    while (y, m) >= (first.year, first.month):
        out.append({'label': datetime.date(y, m, 1).strftime('%B %Y'), 'value': f'{y}-{m:02d}'})
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out


def default_month(today: Optional[datetime.date] = None) -> Optional[str]:
    """Last full calendar month, or the newest month with data if that has none."""
    options = [o['value'] for o in month_options()]
    if not options:
        return None
    today = today or datetime.date.today()
    prev = (today.replace(day=1) - datetime.timedelta(days=1))
    candidate = f'{prev.year}-{prev.month:02d}'
    return candidate if candidate in options else options[0]


def _short_date(d: datetime.date) -> str:
    return f'{d:%B} {d.day}'


# ---------------------------------------------------------------------------
# Report data
# ---------------------------------------------------------------------------
def _ranked(leaderboard, limit):
    """Rank rows (ties share a rank). Returns ``(rows, hidden_ties)``.

    ``hidden_ties`` counts rows cut by ``limit`` that tie the last shown row.
    """
    rows = []
    prev = None
    rank = 0
    num_same = 1
    for name, count, points in leaderboard:
        if prev == (count, points):
            num_same += 1
        else:
            rank += num_same
            num_same = 1
        prev = (count, points)
        rows.append({'rank': rank, 'name': name, 'count': count, 'points': points})
    shown = rows[:limit]
    hidden = 0
    if shown:
        last = shown[-1]
        hidden = sum(1 for r in rows[limit:] if r['rank'] == last['rank'])
    return shown, hidden


def _filter(badges, start, end):
    return [b for b in badges if b.get('date') and start <= b['date'] < end]


def _numbers(badges):
    decks = {_label(b.get('deck')) for b in badges if _label(b.get('deck'))}
    return {
        'badges': len(badges),
        'trainers': len({b['trainer'] for b in badges if b.get('trainer')}),
        'decks': len(decks),
        'locations': len({b['store'] for b in badges if b.get('store')}),
    }


def _deck_rows(badges, limit):
    lb = util.leaderboard.weighted_leaderboard(badges, 'deck')
    rows, hidden = _ranked(lb, limit)
    trainers_by_deck = defaultdict(set)
    icons = {}
    for b in badges:
        name = _label(b.get('deck'))
        if not name:
            continue
        if b.get('trainer'):
            trainers_by_deck[name].add(b['trainer'])
        deck = b.get('deck')
        if isinstance(deck, dict) and name not in icons:
            icons[name] = deck.get('icons') or []
    for r in rows:
        r['trainers'] = len(trainers_by_deck[r['name']])
        r['icons'] = icons.get(r['name'], [])
    return rows, hidden


def _awards(badges, selected):
    """Return ``{award_id: {'title': str, 'lines': [{'trainer': str|None, 'text': str}]}}``."""
    out = {}

    def add(award_id, lines):
        if award_id in selected and lines:
            out[award_id] = {'title': dict(AWARD_SECTIONS)[award_id], 'lines': lines}

    uniq = most_unique(badges, 'trainer', 'deck')
    add('most_unique_decks', [{'trainer': t, 'text': f'{n} different decks'} for t, n in uniq])

    trainer_lb = util.leaderboard.weighted_leaderboard(badges, 'trainer')
    if trainer_lb:
        top = max(p for _, _, p in trainer_lb)
        add('most_points_trainer', [{'trainer': n, 'text': f'{p} pts'} for n, _, p in trainer_lb if p == top])

    add('most_unique_trainers',
        [{'trainer': None, 'text': f'{d} — played by {n} different trainers'}
         for d, n in most_unique(badges, 'deck', 'trainer')])

    deck_lb = util.leaderboard.weighted_leaderboard(badges, 'deck')
    if deck_lb:
        top = max(p for _, _, p in deck_lb)
        add('most_points_deck', [{'trainer': None, 'text': f'{n} — {p} pts'} for n, _, p in deck_lb if p == top])

    add('locked_in',
        [{'trainer': t, 'text': f'{deck} — {c} badges'} for t, _, deck, c in locked_in_players(badges)])
    add('tier_collector',
        [{'trainer': t, 'text': f'{c} tiers'} for t, c in players_with_badges_across_tiers(badges, 4)])

    diversity, avg = extras_rankings(badges)
    if diversity:
        lines = [{'trainer': t, 'text': f'Nomad — {s:.2f}'} for t, s in diversity[:3]]
        lines += [{'trainer': t, 'text': f'Ride or Die — {s:.2f}'} for t, s in diversity[-3:][::-1]]
        add('deck_nomad', lines)
    if avg:
        lines = [{'trainer': t, 'text': f'Regional Raider — {a:.2f} pts/badge'} for t, a in avg[:3]]
        lines += [{'trainer': t, 'text': f'Local Legend — {a:.2f} pts/badge'} for t, a in avg[-3:][::-1]]
        add('regional_raider', lines)
    return out


def build_report(scope, start: datetime.date, end: datetime.date, label: str,
                 sections: Sequence[str] = tuple(DEFAULT_SECTIONS), top_n: int = 5) -> dict:
    """Compute report data for badges with ``start <= date < end`` under ``scope``.

    ``scope`` is a season key or ``util.seasons.OVERALL``. Season standings run
    from the season's start through ``end`` and are left out when the window
    already begins at the season start (the window *is* the season so far).
    """
    sections = set(sections)
    season_badges = util.seasons.read_badges(scope)
    badges = _filter(season_badges, start, end)

    report = {
        'label': label, 'start': start.isoformat(), 'end': end.isoformat(),
        'sections': sorted(sections), 'top_n': top_n, 'empty': not badges,
        'numbers': _numbers(badges),
    }
    trainer_rows, trainer_hidden = _ranked(util.leaderboard.weighted_leaderboard(badges, 'trainer'), top_n)
    report['trainers'] = {'rows': trainer_rows, 'hidden_ties': trainer_hidden}
    deck_rows, deck_hidden = _deck_rows(badges, top_n)
    report['decks'] = {'rows': deck_rows, 'hidden_ties': deck_hidden}

    report['standings'] = None
    if not util.seasons.is_overall(scope):
        season_start, _ = util.seasons.season_bounds(scope)
        if start > season_start:
            to_date = _filter(season_badges, season_start, end)
            rows, hidden = _ranked(util.leaderboard.weighted_leaderboard(to_date, 'trainer'), top_n)
            report['standings'] = {
                'label': util.seasons.season_label(scope),
                'through': (end - datetime.timedelta(days=1)).isoformat(),
                'rows': rows, 'hidden_ties': hidden,
            }

    report['awards'] = _awards(badges, sections)
    return report


# ---------------------------------------------------------------------------
# Text rendering
# ---------------------------------------------------------------------------
def camel_name(name: str) -> str:
    """'Caleb Rogerson' -> 'CalebRogerson' (single token, easy to double-click and replace)."""
    return ''.join((name or '').split())


def name_formatter(style: str) -> Callable[[str], str]:
    """``'mention'`` pings trainers with a saved Discord ID (else CamelCase); ``'camel'`` never pings."""
    if style == 'mention':
        import util.discord
        ids = util.discord.discord_ids()
        return lambda n: f'<@{ids[n]}>' if ids.get(n) else camel_name(n)
    return camel_name


def _plural(n, word):
    return f'{n} {word}' if n == 1 else f'{n} {word}s'


def _rank_lines(rows, fmt_name, detail):
    lines = []
    for r in rows:
        prefix = _RANK_EMOJI.get(r['rank']) or f"{r['rank']}\\."
        lines.append(f"{prefix} {fmt_name(r['name'])} - {detail(r)}")
    return lines


def _tie_note(hidden):
    return f'\n*(+{hidden} more tied at the last spot)*' if hidden else ''


def render_messages(report: dict, name_style: str = 'mention') -> List[str]:
    """Return the starting-draft Discord messages for a report, one per section."""
    fmt = name_formatter(name_style)
    label = report['label']
    sections = set(report['sections'])
    msgs: List[str] = []

    if 'numbers' in sections:
        n = report['numbers']
        msgs.append('\n'.join([
            '📊 **By the Numbers**',
            f"- **{n['badges']}** badges earned",
            f"- **{n['trainers']}** unique trainers",
            f"- **{n['decks']}** different decks",
            f"- **{n['locations']}** different locations",
        ]))

    if 'trainers' in sections and report['trainers']['rows']:
        lines = _rank_lines(report['trainers']['rows'], fmt, lambda r: _plural(r['count'], 'badge'))
        msgs.append('\n'.join([
            f'🏅 **Top Trainers - {label}**', '', *lines, '',
            'Ranked by badge count, tiebroken by points. Full standings available '
            '[online](https://badges.areazerotcg.com).',
        ]) + _tie_note(report['trainers']['hidden_ties']))

    if 'decks' in sections and report['decks']['rows']:
        lines = _rank_lines(
            report['decks']['rows'], lambda d: d,
            lambda r: f"{_plural(r['count'], 'badge')}, {_plural(r['trainers'], 'trainer')}")
        msgs.append('\n'.join([f'🃏 **Top Decks - {label}**', '', *lines])
                    + _tie_note(report['decks']['hidden_ties']))

    standings = report.get('standings')
    if 'standings' in sections and standings and standings['rows']:
        through = _short_date(datetime.date.fromisoformat(standings['through']))
        lines = _rank_lines(standings['rows'], fmt, lambda r: _plural(r['count'], 'badge'))
        msgs.append('\n'.join([
            f"🏆 **{standings['label']} Standings** *(through {through})*", '', *lines,
        ]) + _tie_note(standings['hidden_ties']))

    awards = report.get('awards') or {}
    if awards:
        blocks = [f'🎖️ **Awards - {label}**']
        for award in awards.values():
            lines = [
                f"- {fmt(l['trainer'])} — {l['text']}" if l['trainer'] else f"- {l['text']}"
                for l in award['lines']
            ]
            blocks.append('\n'.join([f"**{award['title']}**", *lines]))
        msgs.append('\n\n'.join(blocks))

    if msgs:
        msgs[0] = f'📅 **{label} Recap**\n\n{msgs[0]}'
    return msgs


def join_draft(messages: Sequence[str]) -> str:
    """Join messages into the single editable draft (one delimiter line between each)."""
    return f'\n\n{MESSAGE_DELIMITER}\n\n'.join(messages)


def split_draft(draft: str) -> List[str]:
    """Split an edited draft back into postable messages (<= Discord's 2000 char limit)."""
    import re
    chunks = [c.strip() for c in re.split(r'^\s*-{5,}\s*$', draft or '', flags=re.MULTILINE)]
    out: List[str] = []
    for chunk in chunks:
        while len(chunk) > DISCORD_LIMIT:
            cut = chunk.rfind('\n', 0, DISCORD_LIMIT)
            cut = cut if cut > 0 else DISCORD_LIMIT
            out.append(chunk[:cut].strip())
            chunk = chunk[cut:].strip()
        if chunk:
            out.append(chunk)
    return out
