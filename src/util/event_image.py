"""Render one event's standings to a PNG (headless Chromium via Playwright).

The picture mirrors the home page's "Recent Events" card
(:mod:`components.event_card`). Same approach as :mod:`util.report_image`:
build static HTML, screenshot the card, and do it in a subprocess
(``python -m util.event_image``) because production serves under gevent.
"""
import html
import json
import logging
import os
import subprocess
import sys

import components.event_card
import util.names

logger = logging.getLogger(__name__)

_SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def payload_for(event):
    """Reduce an event record to what the image needs.

    Names are abbreviated here, in the app process, so the picture matches what
    the public pages show.
    """
    rows = []
    for standing in components.event_card.sorted_standings(event):
        deck = standing.get('deck') or {}
        rows.append({
            'placement': standing.get('placement'),
            'trainer': util.names.public_name(standing.get('trainer', '')),
            'deck_name': deck.get('name', ''),
            'icons': deck.get('icons') or [],
            'earned': bool(standing.get('earned_badge')),
        })
    return {
        'store': event.get('store') or 'Event',
        'date': components.event_card.format_date(event.get('date')),
        'tier': str(event.get('tier') or '').title(),
        'format': event.get('format') or '',
        'players': event.get('players'),
        'rows': rows,
    }


def _build_html(data):
    import util.discord_image as di

    meta = [
        (data.get('tier'), 'bg-primary'),
        (data.get('format'), 'bg-secondary'),
        (f"{data['players']} players" if data.get('players') else '', 'bg-info'),
    ]
    meta_html = ''.join(
        f'<span class="badge {color} me-1">{html.escape(str(text))}</span>'
        for text, color in meta if text
    )

    # The same deck often shows up more than once, so fetch each sprite once.
    icons = {icon for row in data['rows'] for icon in row['icons'] if icon}
    sprites = {icon: di._sprite_data_uri(icon) for icon in icons}

    rows = []
    for row in data['rows']:
        deck_icons = ''.join(
            f'<img src="{sprites[icon]}" style="height:36px;width:auto">'
            for icon in row['icons'] if sprites.get(icon)
        )
        placement = '' if row['placement'] is None else html.escape(str(row['placement']))
        check = '<span class="check">&#10003;</span>' if row['earned'] else ''
        weight = ' fw-semibold' if row['earned'] else ''
        rows.append(
            f'<tr><td class="text-center">{placement}</td>'
            f'<td class="text-nowrap{weight}">{html.escape(row["trainer"])}</td>'
            f'<td><span class="d-inline-flex align-items-center">{deck_icons}'
            f'<span class="ms-1">{html.escape(row["deck_name"])}</span></span></td>'
            f'<td class="text-center">{check}</td></tr>'
        )

    return f'''<!DOCTYPE html>
<html><head>
  <meta charset="utf-8">
  <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
  <style>
    body {{ margin: 0; background: transparent; }}
    .card {{ width: 640px; }}
    td {{ height: 44px; vertical-align: middle; }}
    .check {{ display: inline-block; width: 22px; height: 22px; line-height: 22px; border-radius: 50%;
              background: #198754; color: #fff; font-size: 14px; font-weight: bold; }}
  </style>
</head><body>
  <div class="card overflow-hidden">
    <div class="card-header">
      <div class="h4 mb-1">{html.escape(data["store"])}</div>
      <div class="text-muted small mb-2">{html.escape(data["date"])}</div>
      <div>{meta_html}</div>
    </div>
    <table class="table mb-0">
      <thead><tr><th class="text-center">#</th><th>Trainer</th><th>Deck</th><th class="text-center">Badge</th></tr></thead>
      <tbody>{''.join(rows)}</tbody>
    </table>
  </div>
</body></html>'''


def event_to_bytes(data):
    """Render ``data`` (see :func:`payload_for`) to PNG bytes."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 640, 'height': 800})
        page.set_content(_build_html(data), wait_until='networkidle')
        # omit_background keeps the rounded corners transparent.
        png = page.locator('.card').screenshot(omit_background=True)
        browser.close()
    return png


def generate_png(event, timeout=60):
    """Return PNG bytes for an event, or None if there's nothing to draw / rendering fails."""
    data = payload_for(event)
    if not data['rows']:
        return None
    try:
        result = subprocess.run(
            [sys.executable, '-m', 'util.event_image'],
            input=json.dumps(data, default=str).encode(),
            capture_output=True, timeout=timeout, cwd=_SRC_DIR,
        )
    except Exception as e:
        logger.warning('Failed to generate event image: %s', e)
        return None
    if result.returncode != 0 or not result.stdout:
        logger.warning('Event image process failed: %s', result.stderr.decode(errors='replace'))
        return None
    return result.stdout


if __name__ == '__main__':
    sys.stdout.buffer.write(event_to_bytes(json.loads(sys.stdin.read())))
