"""Temporary website feature gates; implementation and stored data remain intact."""
from flask import abort, current_app

ENABLE_BIOLOGICAL_EVALUATION = False


def biological_evaluation_enabled():
    return current_app.config.get('ENABLE_BIOLOGICAL_EVALUATION', ENABLE_BIOLOGICAL_EVALUATION)


def require_biological_evaluation():
    if not biological_evaluation_enabled():
        abort(404)


def is_biological_experiment(saved):
    return any(saved.get(field, {}).get('benchmark_mode') == 'biological'
               for field in ('payload', 'form'))
