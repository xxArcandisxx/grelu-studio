"""Saved-run history, reproducible reruns, and standalone report exports."""
from datetime import datetime
from zoneinfo import ZoneInfo
import sqlite3
from werkzeug.utils import secure_filename
from flask import Blueprint, abort, current_app, jsonify, make_response, redirect, render_template, request

from experiment_store import REPEAT_PATHS, StoredExperimentError, claim_name_prompt, delete_experiment, experiment, list_experiments, rename_experiment
from report_builder import build_report

experiments = Blueprint('experiments',__name__)


@experiments.before_request
def guard_disabled_snapshots():
    identifier = (request.view_args or {}).get('experiment_id')
    if identifier:
        from feature_flags import biological_evaluation_enabled, is_biological_experiment
        if not biological_evaluation_enabled():
            saved = experiment(identifier)
            if saved and is_biological_experiment(saved):
                abort(404)


@experiments.app_errorhandler(StoredExperimentError)
@experiments.app_errorhandler(sqlite3.Error)
def storage_error(error):
    current_app.logger.exception('Experiment storage operation failed')
    return 'Saved experiment storage could not be read or written. No completed save is confirmed; existing records were retained.',500


@experiments.app_template_filter('display_time')
def display_time(value):
    timestamp = datetime.fromisoformat(value)
    return timestamp.astimezone(ZoneInfo(current_app.config.get('DISPLAY_TIMEZONE','Asia/Kolkata'))).strftime('%d %b %Y · %I:%M %p %Z')



def owned(experiment_id):
    saved = experiment(experiment_id)
    if not saved:
        abort(404)
    return saved


@experiments.get('/experiments')
def history():
    try:
        page = max(1,min(100000,int(request.args.get('page','1'))))
    except ValueError:
        page = 1
    query, workflow = request.args.get('q','')[:150],request.args.get('workflow','')[:80]
    rows,total,workflows = list_experiments(query,workflow,page)
    response = make_response(render_template('experiments.html',title='Experiment history',mode='experiments',
        runs=rows,total=total,workflows=workflows,page=page,query=query,workflow=workflow))
    response.headers['Cache-Control']='no-store'
    return response


@experiments.get('/experiments/<experiment_id>')
def detail(experiment_id):
    saved = owned(experiment_id)
    if saved['payload'].get('dataset_mode') == 'split' or saved['payload'].get('benchmark_mode') == 'biological':
        choices = {'local':{}, 'zoo':[]}
    else:
        from studio_web import model_choices
        choices = model_choices()
    response = make_response(render_template('experiment.html',title=saved['title'],mode='experiments',
        saved=saved,report=build_report(saved),choices=choices,can_repeat=saved.get('path') in REPEAT_PATHS))
    response.headers['Cache-Control']='no-store'
    return response


@experiments.get('/experiments/<experiment_id>/record.json')
def record(experiment_id):
    saved = owned(experiment_id)
    response = jsonify({key:saved[key] for key in ('id','title','workflow','created','payload','form','metadata')})
    filename=secure_filename(saved['workflow']) or 'analysis'
    response.headers['Content-Disposition']=f'attachment; filename="grelu-{filename}-{experiment_id[:8]}.json"'
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Cache-Control']='no-store'
    return response


@experiments.get('/experiments/<experiment_id>/report.html')
def report(experiment_id):
    saved = owned(experiment_id)
    response = make_response(render_template('report.html',saved=saved,report=build_report(saved)))
    response.headers.update({'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store',
        'Content-Disposition':f'attachment; filename="grelu-report-{experiment_id[:8]}.html"',
        'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'"})
    return response


@experiments.post('/experiments/<experiment_id>/delete')
def delete(experiment_id):
    from lab_views import check_csrf
    check_csrf()
    owned(experiment_id)
    delete_experiment(experiment_id)
    return redirect('/experiments')


@experiments.post('/experiments/<experiment_id>/name-prompt')
def name_prompt(experiment_id):
    from lab_views import check_csrf
    check_csrf()
    owned(experiment_id)
    response = jsonify(title=claim_name_prompt(experiment_id))
    response.headers['Cache-Control'] = 'no-store'
    return response


@experiments.post('/experiments/<experiment_id>/rename')
def rename(experiment_id):
    from lab_views import check_csrf
    check_csrf()
    owned(experiment_id)
    try:
        title = rename_experiment(experiment_id, request.form.get('title', ''))
    except ValueError as error:
        return jsonify(error=str(error)), 400
    if title is None:
        abort(404)
    response = jsonify(title=title)
    response.headers['Cache-Control'] = 'no-store'
    return response
