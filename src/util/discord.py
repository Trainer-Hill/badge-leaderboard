import json
import logging
import os

import requests

import util.data

logger = logging.getLogger(__name__)

# Keep discord_ids.json alongside the badge data: in the mounted data dir when
# TH_BL_DATA_DIR is set (Docker), else next to src/ as before (local dev).
if util.data.DATA_DIR:
    _DISCORD_IDS_FILE = util.data.data_path('discord_ids.json')
else:
    _DISCORD_IDS_FILE = os.path.join(os.path.dirname(__file__), '..', 'discord_ids.json')
_WEBHOOK_URL = os.getenv('TH_BL_DISCORD_WEBHOOK')


def _load_discord_ids():
    try:
        with open(_DISCORD_IDS_FILE, 'r') as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _ensure_file():
    """Replace directory with empty JSON file if Docker created one in place of the missing file."""
    if os.path.isdir(_DISCORD_IDS_FILE):
        try:
            os.rmdir(_DISCORD_IDS_FILE)
        except OSError as e:
            logger.warning('Cannot remove discord_ids.json directory (Docker bind mount?): %s', e)
            return False
    if not os.path.exists(_DISCORD_IDS_FILE):
        with open(_DISCORD_IDS_FILE, 'w') as f:
            json.dump({}, f)
    return True


def save_discord_id(trainer, discord_id):
    if not _ensure_file():
        logger.warning('Skipping Discord ID save for %s: file not writable', trainer)
        return
    ids = _load_discord_ids()
    ids[trainer] = discord_id
    with open(_DISCORD_IDS_FILE, 'w') as f:
        json.dump(ids, f, indent=2)


def rename_trainer(old_name, new_name):
    """Move ``old_name``'s saved Discord ID onto ``new_name`` (a rename/merge).

    If ``new_name`` already has an ID on file, ``old_name``'s is dropped
    rather than overwriting it -- the target identity's ID wins.
    """
    if not _ensure_file():
        logger.warning('Skipping Discord ID rename for %s: file not writable', old_name)
        return
    ids = _load_discord_ids()
    old_id = ids.pop(old_name, None)
    if old_id and new_name not in ids:
        ids[new_name] = old_id
    with open(_DISCORD_IDS_FILE, 'w') as f:
        json.dump(ids, f, indent=2)


def discord_ids():
    """Return ``{trainer: discord_id}`` for every trainer with a saved ID."""
    return _load_discord_ids()


def mention_for(trainer):
    discord_id = _load_discord_ids().get(trainer)
    if discord_id:
        return f'<@{discord_id}>'
    return trainer


def webhook_configured():
    return bool(_WEBHOOK_URL)


def post_report(messages, image_bytes=None, image_name='recap.png'):
    """Post recap ``messages`` in order via the webhook; attach the image to the first.

    Returns one ``(ok, detail)`` tuple per message so the caller can show what
    actually went out. Only user mentions can ping (never @everyone/@here).
    """
    import time
    if not _WEBHOOK_URL:
        return [(False, 'No Discord webhook configured (TH_BL_DISCORD_WEBHOOK).')]

    results = []
    for i, content in enumerate(messages):
        payload = {'content': content, 'allowed_mentions': {'parse': ['users']}}
        try:
            if i == 0 and image_bytes:
                resp = requests.post(
                    _WEBHOOK_URL,
                    data={'payload_json': json.dumps(payload)},
                    files={'file': (image_name, image_bytes, 'image/png')},
                    timeout=20,
                )
            else:
                resp = requests.post(_WEBHOOK_URL, json=payload, timeout=10)
            resp.raise_for_status()
            results.append((True, 'sent'))
        except Exception as e:
            logger.error('Failed to post report message %d to Discord: %s', i + 1, e)
            results.append((False, str(e)))
            break  # keep the remaining messages from posting out of order
        time.sleep(0.7)  # stay under the webhook rate limit
    return results



def post_badge(badge):
    """Post a new badge announcement to Discord via webhook."""
    if not _WEBHOOK_URL:
        return

    image_bytes = None
    try:
        import subprocess, sys
        src_dir = os.path.dirname(os.path.dirname(__file__))
        result = subprocess.run(
            [sys.executable, '-m', 'util.discord_image'],
            input=json.dumps(badge, default=str).encode(),
            capture_output=True,
            timeout=30,
            cwd=src_dir,
        )
        if result.returncode == 0:
            image_bytes = result.stdout
        else:
            logger.warning('Badge image process failed: %s', result.stderr.decode())
    except Exception as e:
        logger.warning('Failed to generate badge image: %s', e)

    mention = mention_for(badge.get('trainer', 'Someone'))
    payload = {'content': f'Congrats to {mention} on earning their badge!'}

    try:
        if image_bytes:
            requests.post(
                _WEBHOOK_URL,
                data={'payload_json': json.dumps(payload)},
                files={'file': ('badge.png', image_bytes, 'image/png')},
                timeout=10,
            )
        else:
            requests.post(_WEBHOOK_URL, json=payload, timeout=10)
    except Exception as e:
        logger.error('Failed to post badge to Discord: %s', e)


if __name__ == '__main__':
    logging.basicConfig(level=logging.DEBUG)

    sample = {
        'trainer': 'Test Trainer',
        'pronouns': 'their',
        'deck': {'id': 'charizard', 'name': 'Charizard ex', 'icons': ['charizard']},
        'store': 'Area Zero TCG',
        'date': '2025-01-01',
        'color': '#e25822',
        'background': 'Fire',
        'tier': 'League Cup',
        'format': 'standard',
    }

    post_badge(sample)
    print('Done')
