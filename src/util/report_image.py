"""Render a recap report's leaderboards to a PNG (headless Chromium via Playwright).

Same approach as :mod:`util.discord_image`: build static HTML, screenshot the
card. Generation runs in a subprocess (``python -m util.report_image``) because
production serves under gevent, which doesn't mix with Playwright's sync API.
"""
import html
import json
import os
import subprocess
import sys

_SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _rows_html(rows, name_fn, extra_fn):
    out = []
    for r in rows:
        out.append(
            f'<tr><td class="text-center">{r["rank"]}</td>'
            f'<td>{name_fn(r)}</td>'
            f'<td class="text-center">{r["count"]}</td>'
            f'<td class="text-center">{extra_fn(r)}</td></tr>'
        )
    return ''.join(out)


def _table(title, extra_header, rows, name_fn, extra_fn):
    return f'''<div class="col">
      <table class="table table-sm table-bordered bg-white mb-0">
        <thead><tr><th colspan="2">{html.escape(title)}</th><th class="text-center">Badges</th>
        <th class="text-center">{extra_header}</th></tr></thead>
        <tbody>{_rows_html(rows, name_fn, extra_fn)}</tbody>
      </table></div>'''


def _build_html(data):
    import util.discord_image as di
    import util.names

    cols = []
    trainers = (data.get('trainers') or [])
    decks = (data.get('decks') or [])
    if trainers:
        cols.append(_table(
            'Trainer', 'Points', trainers,
            lambda r: html.escape(util.names.public_name(r['name'])),
            lambda r: r['points']))
    if decks:
        def deck_cell(r):
            sprites = ''.join(
                f'<img src="{uri}" style="height:36px;width:auto">'
                for icon in r.get('icons') or []
                for uri in [di._sprite_data_uri(icon)] if uri
            )
            return f'<span class="d-inline-flex align-items-center">{sprites}<span class="ms-1">{html.escape(r["name"])}</span></span>'
        cols.append(_table('Deck', 'Trainers', decks, deck_cell, lambda r: r['trainers']))

    title = html.escape(data.get('title', 'Recap'))
    return f'''<!DOCTYPE html>
<html><head>
  <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
  <style>body {{ margin:0; background:#f1f3f5; }} .recap {{ padding:20px; width:{'1000' if len(cols) > 1 else '560'}px; }}</style>
</head><body>
  <div class="recap">
    <h3 class="mb-3">{title}</h3>
    <div class="row g-3">{''.join(cols)}</div>
    <div class="text-muted small mt-2">Ranked by badge count, tiebroken by points &middot; badges.areazerotcg.com</div>
  </div>
</body></html>'''


def report_to_bytes(data):
    """Render ``data`` (see :func:`payload_for`) to PNG bytes."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1100, 'height': 800})
        page.set_content(_build_html(data), wait_until='networkidle')
        png = page.locator('.recap').screenshot()
        browser.close()
    return png


def payload_for(report):
    """Reduce a :func:`util.reports.build_report` dict to what the image needs."""
    sections = set(report['sections'])
    return {
        'title': f"{report['label']} Leaderboard",
        'trainers': report['trainers']['rows'] if 'trainers' in sections else [],
        'decks': report['decks']['rows'] if 'decks' in sections else [],
    }


def generate_png(report, timeout=60):
    """Return PNG bytes for a report, or None if there's nothing to draw / rendering fails."""
    data = payload_for(report)
    if not data['trainers'] and not data['decks']:
        return None
    try:
        result = subprocess.run(
            [sys.executable, '-m', 'util.report_image'],
            input=json.dumps(data, default=str).encode(),
            capture_output=True, timeout=timeout, cwd=_SRC_DIR,
        )
    except Exception:
        return None
    return result.stdout if result.returncode == 0 and result.stdout else None


if __name__ == '__main__':
    sys.stdout.buffer.write(report_to_bytes(json.loads(sys.stdin.read())))
