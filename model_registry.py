"""Persistent, workspace-managed model registrations."""
import hashlib
import json
import os
import tempfile
import unicodedata
import fcntl
from contextlib import contextmanager
from pathlib import Path
from threading import RLock

from flask import current_app

registry_lock = RLock()
_STATE_KEY = '__disabled_models__'


def lab_root():
    path = Path(current_app.config.get('LAB_ROOT') or Path(current_app.instance_path) / 'lab')
    path.mkdir(parents=True, exist_ok=True)
    return path


def registrations():
    path = lab_root() / 'models.json'
    with registry_lock:
        entries = json.loads(path.read_text()) if path.exists() else {}
        entries.pop(_STATE_KEY, None)
        return entries


def _write_json(path, entries):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, prefix='.models-', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(entries, stream, ensure_ascii=False)
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def _write_registrations(entries, disabled=None):
    state = dict(entries)
    state[_STATE_KEY] = sorted(disabled_models() if disabled is None else disabled)
    _write_json(lab_root() / 'models.json', state)


def disabled_models():
    with registry_lock:
        path = lab_root() / 'models.json'
        registry = json.loads(path.read_text()) if path.exists() else {}
        legacy = lab_root() / 'disabled-models.json'
        values = registry.get(_STATE_KEY)
        if values is None:
            values = json.loads(legacy.read_text()) if legacy.exists() else []
        if not isinstance(values, list) or any(key not in ('demo', 'human') for key in values):
            raise ValueError('Invalid disabled model state.')
        return set(values)


def set_builtin_available(key, available, configured):
    if key not in ('demo', 'human') or key not in configured:
        raise ValueError('Choose a configured built-in or external model.')
    with _registry_mutation():
        disabled = disabled_models()
        if available:
            disabled.discard(key)
        else:
            disabled.add(key)
        _write_registrations(registrations(), disabled)


def remove_all_models(configured):
    """Remove registrations and disable configured built-ins in one atomic write.

    Registrations committed after this operation, including from running jobs,
    remain available. Checkpoints and experiment records are never touched.
    """
    with _registry_mutation():
        entries = registrations()
        disabled = disabled_models()
        builtin = {'demo', 'human'} & set(configured)
        count = len(entries) + len(builtin - disabled)
        if not count:
            raise ValueError('No active models are available to remove.')
        _write_registrations({}, disabled | builtin)
        return count


@contextmanager
def _registry_mutation():
    with registry_lock:
        with (lab_root() / '.models.lock').open('a') as lockfile:
            fcntl.flock(lockfile, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lockfile, fcntl.LOCK_UN)


def validate_display_name(name, entries=None, reserved_names=(), exclude_key=None):
    if not isinstance(name, str) or any(unicodedata.category(char) == 'Cc' for char in name):
        raise ValueError('Model names must not contain control characters.')
    name = name.strip()
    if not name or len(name) > 80:
        raise ValueError('Enter a model name between 1 and 80 characters.')
    entries = registrations() if entries is None else entries
    others = list(reserved_names) + [value.get('display_name') or value.get('provenance', {}).get('model_id', '')
                                     for key, value in entries.items() if key != exclude_key]
    if any(name.casefold() == str(other).strip().casefold() for other in others):
        raise ValueError('A model with this name already exists.')
    return name


def save_registration(key, spec, label, origin, *, display_name=None, reserved_names=()):
    if key == _STATE_KEY:
        raise ValueError('Invalid model ID.')
    from importlib.metadata import version
    with Path(spec['path']).open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    entry = {'spec': spec, 'provenance': {'model_id': label, 'checkpoint_sha256': digest,
             'torch_version': version('torch'), 'origin': origin}}
    if spec.get('source') == 'studio_trained' and display_name is None:
        entry['display_name'] = label
    with _registry_mutation():
        entries = registrations()
        if display_name is not None:
            entry['display_name'] = validate_display_name(display_name, entries, reserved_names)
            if key in entries:
                raise ValueError('This model ID is already registered.')
        entries[key] = entry
        _write_registrations(entries)
    return key


def rename_registration(key, name, reserved_names=()):
    with _registry_mutation():
        entries = registrations()
        entry = entries.get(key)
        if not entry or entry.get('spec', {}).get('source') != 'studio_trained':
            raise ValueError('Only user-trained and fine-tuned models can be renamed.')
        name = validate_display_name(name, entries, reserved_names, exclude_key=key)
        entry['display_name'] = name
        _write_registrations(entries)
    return name


def remove_registration(key):
    with _registry_mutation():
        entries = registrations()
        if key not in entries:
            raise ValueError('Choose a workspace-managed model.')
        del entries[key]
        _write_registrations(entries)


def remove_job_registration(job_id):
    key = 'local-' + job_id[:12]
    expected = lab_root() / 'jobs' / job_id / 'model.pt'
    with _registry_mutation():
        entries = registrations()
        spec = entries.get(key, {}).get('spec', {})
        if spec.get('source') == 'studio_trained' and spec.get('path') == str(expected):
            del entries[key]
            _write_registrations(entries)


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
