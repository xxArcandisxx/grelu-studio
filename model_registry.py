"""Persistent, workspace-managed model registrations."""
import hashlib
import json
import os
import tempfile
import unicodedata
from pathlib import Path
from threading import RLock

from flask import current_app

registry_lock = RLock()


def lab_root():
    path = Path(current_app.config.get('LAB_ROOT') or Path(current_app.instance_path) / 'lab')
    path.mkdir(parents=True, exist_ok=True)
    return path


def registrations():
    path = lab_root() / 'models.json'
    with registry_lock:
        return json.loads(path.read_text()) if path.exists() else {}


def _write_registrations(entries):
    path = lab_root() / 'models.json'
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, prefix='.models-', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(entries, stream, ensure_ascii=False)
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def save_registration(key, spec, label, origin):
    from importlib.metadata import version
    with Path(spec['path']).open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    entry = {'spec': spec, 'provenance': {'model_id': label, 'checkpoint_sha256': digest,
             'torch_version': version('torch'), 'origin': origin}}
    if spec.get('source') == 'studio_trained':
        entry['display_name'] = label
    with registry_lock:
        entries = registrations()
        entries[key] = entry
        _write_registrations(entries)
    return key


def rename_registration(key, name, reserved_names=()):
    if not isinstance(name, str) or any(unicodedata.category(char) == 'Cc' for char in name):
        raise ValueError('Model names must not contain control characters.')
    name = name.strip()
    if not name or len(name) > 80:
        raise ValueError('Enter a model name between 1 and 80 characters.')
    with registry_lock:
        entries = registrations()
        entry = entries.get(key)
        if not entry or entry.get('spec', {}).get('source') != 'studio_trained':
            raise ValueError('Only user-trained and fine-tuned models can be renamed.')
        other_names = list(reserved_names) + [value.get('display_name') or value.get('provenance', {}).get('model_id', '')
                                              for other, value in entries.items() if other != key]
        if any(name.casefold() == str(other).strip().casefold() for other in other_names):
            raise ValueError('A model with this name already exists.')
        entry['display_name'] = name
        _write_registrations(entries)
    return name


def remove_registration(key):
    with registry_lock:
        entries = registrations()
        if key not in entries:
            raise ValueError('Choose a workspace-managed model.')
        del entries[key]
        path = lab_root() / 'models.json'
        path.write_text(json.dumps(entries))


def sync_models():
    from studio_web import MODELS, PROVENANCE
    with registry_lock:
        entries = registrations()
        for key in list(MODELS):
            if key.startswith('local-') and key not in entries:
                MODELS.pop(key, None)
                PROVENANCE.pop(key, None)
        for key, value in entries.items():
            MODELS[key] = value['spec']
            PROVENANCE[key] = value['provenance']
