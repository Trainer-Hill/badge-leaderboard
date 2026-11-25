"""Admin tool: build a recap report and post it to Discord.

Pick a period and which sections to feature, generate a draft, edit the wording
freely, then send. The draft is one text box; messages are separated by a
``-----`` line (edit those to change how it's split into Discord posts). The
leaderboard image, if enabled, is attached to the first message.
"""
import base64
import datetime
import logging

import dash
import dash_auth
import dash_bootstrap_components as dbc
from dash import html, dcc, Output, Input, State

import components.layout_access_control
import util.auth
import util.discord
import util.report_image
import util.reports
import util.seasons

logger = logging.getLogger(__name__)

ROLES = ['admin']

dash.register_page(
    __name__,
    path='/admin/reports',
    name='Reports',
)

PREFIX = 'reports'
period_type = f'{PREFIX}-period-type'
month_pick = f'{PREFIX}-month'
season_pick = f'{PREFIX}-season'
date_range = f'{PREFIX}-dates'
month_wrap = f'{PREFIX}-month-wrap'
season_wrap = f'{PREFIX}-season-wrap'
range_wrap = f'{PREFIX}-range-wrap'
base_sections = f'{PREFIX}-sections'
award_sections = f'{PREFIX}-awards'
top_n_input = f'{PREFIX}-top-n'
name_style = f'{PREFIX}-name-style'
include_image = f'{PREFIX}-image'
generate_btn = f'{PREFIX}-generate'
preview_img_btn = f'{PREFIX}-preview-image'
send_btn = f'{PREFIX}-send'
draft_box = f'{PREFIX}-draft'
status = f'{PREFIX}-status'
image_preview = f'{PREFIX}-image-preview'


def _period(ptype, month, season, dates):
    """Resolve the form's period fields to ``(scope, start, end, label)`` or None."""
    if ptype == 'month' and month:
        year, mon = (int(x) for x in month.split('-'))
        start, end = util.reports.month_bounds(year, mon)
        return util.reports.season_for_date(start), start, end, start.strftime('%B %Y')
    if ptype == 'season' and season is not None:
        scope = util.seasons.resolve_season(season)
        start, end = util.seasons.season_bounds(scope)
        return scope, start, end, util.seasons.season_label(scope)
    if ptype == 'overall':
        return util.seasons.OVERALL, datetime.date.min, datetime.date.max, 'All Time'
    if ptype == 'custom' and dates and dates[0] and dates[1]:
        start = datetime.date.fromisoformat(dates[0])
        last = datetime.date.fromisoformat(dates[1])
        end = last + datetime.timedelta(days=1)
        return (util.seasons.OVERALL, start, end,
                f'{start:%b} {start.day} - {last:%b} {last.day}, {last.year}')
    return None


def _report(ptype, month, season, dates, sections, awards, top_n):
    period = _period(ptype, month, season, dates)
    if not period:
        return None
    scope, start, end, label = period
    return util.reports.build_report(
        scope, start, end, label,
        sections=list(sections or []) + list(awards or []),
        top_n=max(1, int(top_n or 5)),
    )


def _draft(report, style):
    return util.reports.join_draft(util.reports.render_messages(report, style))


@components.layout_access_control.enforce_roles(ROLES)
def layout(**kwargs):
    default_month = util.reports.default_month()
    months = util.reports.month_options()
    seasons = [o for o in util.seasons.nav_season_options() if o['value'] != util.seasons.OVERALL]

    initial = ''
    if default_month:
        report = _report('month', default_month, None, None, util.reports.DEFAULT_SECTIONS, [], 5)
        initial = _draft(report, 'mention') if report else ''

    webhook_ok = util.discord.webhook_configured()
    form = dbc.Card(dbc.CardBody([
        dbc.Label('Period'),
        dbc.RadioItems(
            id=period_type, value='month', inline=True,
            options=[
                {'label': 'Month', 'value': 'month'},
                {'label': 'Season', 'value': 'season'},
                {'label': 'All time', 'value': 'overall'},
                {'label': 'Custom range', 'value': 'custom'},
            ],
        ),
        html.Div(dcc.Dropdown(id=month_pick, options=months, value=default_month, clearable=False),
                 id=month_wrap, className='mt-2'),
        html.Div(dcc.Dropdown(id=season_pick, options=seasons, value=seasons[0]['value'] if seasons else None,
                              clearable=False),
                 id=season_wrap, className='mt-2', style={'display': 'none'}),
        html.Div(dcc.DatePickerRange(id=date_range, display_format='YYYY-MM-DD'),
                 id=range_wrap, className='mt-2', style={'display': 'none'}),

        dbc.Label('Sections to feature', class_name='mt-3'),
        dbc.Checklist(
            id=base_sections, value=util.reports.DEFAULT_SECTIONS, inline=True,
            options=[{'label': l, 'value': v} for v, l in util.reports.BASE_SECTIONS],
        ),
        dbc.Label('Awards (for the period)', class_name='mt-2'),
        dbc.Checklist(
            id=award_sections, value=[], inline=True,
            options=[{'label': l, 'value': v} for v, l in util.reports.AWARD_SECTIONS],
        ),
        dbc.Row([
            dbc.Col([
                dbc.Label('Top N', class_name='mt-3'),
                dbc.Input(id=top_n_input, type='number', min=1, max=25, step=1, value=5),
            ], xs=4, md=2),
            dbc.Col([
                dbc.Label('Names', class_name='mt-3'),
                dbc.RadioItems(id=name_style, value='mention', inline=True, options=[
                    {'label': 'Ping if known', 'value': 'mention'},
                    {'label': 'Plain CamelCase', 'value': 'camel'},
                ]),
            ], xs=8, md=4),
            dbc.Col([
                dbc.Label('Image', class_name='mt-3'),
                dbc.Switch(id=include_image, label='Attach leaderboard image', value=True),
            ], xs=12, md=6),
        ]),
        dbc.Button([html.I(className='fas fa-wand-magic-sparkles me-1'), 'Generate draft'],
                   id=generate_btn, color='primary', class_name='mt-3'),
        html.Span(' Replaces the draft below (including any edits).', className='text-muted small ms-2'),
    ]), class_name='mb-3')

    draft = dbc.Card(dbc.CardBody([
        dbc.Label('Draft'),
        html.P(f'Edit freely. A line of {util.reports.MESSAGE_DELIMITER} starts a new Discord message; '
               'the image goes with the first one.', className='text-muted small mb-1'),
        dbc.Textarea(id=draft_box, value=initial, style={'height': '420px', 'fontFamily': 'monospace'}),
        html.Div([
            dbc.Button([html.I(className='fas fa-image me-1'), 'Preview image'],
                       id=preview_img_btn, color='secondary', outline=True, class_name='me-2'),
            dbc.Button([html.I(className='fab fa-discord me-1'), 'Send to Discord'],
                       id=send_btn, color='success', disabled=not webhook_ok),
            html.Span('' if webhook_ok else ' TH_BL_DISCORD_WEBHOOK is not set, so sending is disabled.',
                      className='text-danger small ms-2'),
        ], className='mt-3'),
        html.Div(id=status, className='mt-3'),
        dcc.Loading(html.Div(id=image_preview, className='mt-3'), type='circle'),
    ]))

    return dbc.Container([
        html.H2('Reports'),
        html.P('Build a recap, tweak the wording, and post it to Discord.', className='text-muted'),
        form,
        draft,
        html.Div(style={'marginBottom': '128px'}),
    ], fluid=True)


@dash_auth.protected_callback(
    Output(month_wrap, 'style'),
    Output(season_wrap, 'style'),
    Output(range_wrap, 'style'),
    Input(period_type, 'value'),
    groups=ROLES,
)
def _toggle_period_inputs(ptype):
    def style(name):
        return {'display': 'block' if ptype == name else 'none'}
    return style('month'), style('season'), style('custom')


@dash_auth.protected_callback(
    Output(draft_box, 'value'),
    Output(status, 'children', allow_duplicate=True),
    Input(generate_btn, 'n_clicks'),
    State(period_type, 'value'),
    State(month_pick, 'value'),
    State(season_pick, 'value'),
    State(date_range, 'start_date'),
    State(date_range, 'end_date'),
    State(base_sections, 'value'),
    State(award_sections, 'value'),
    State(top_n_input, 'value'),
    State(name_style, 'value'),
    groups=ROLES,
    prevent_initial_call=True,
)
def _generate(n_clicks, ptype, month, season, d_start, d_end, sections, awards, top_n, style):
    if not n_clicks:
        raise dash.exceptions.PreventUpdate
    report = _report(ptype, month, season, (d_start, d_end), sections, awards, top_n)
    if report is None:
        return dash.no_update, dbc.Alert('Pick a period first.', color='danger')
    if report['empty']:
        return '', dbc.Alert(f"No badges in {report['label']}.", color='warning')
    messages = util.reports.render_messages(report, style)
    if not messages:
        return '', dbc.Alert('Nothing selected to feature.', color='warning')
    return util.reports.join_draft(messages), None


@dash_auth.protected_callback(
    Output(image_preview, 'children'),
    Input(preview_img_btn, 'n_clicks'),
    State(period_type, 'value'),
    State(month_pick, 'value'),
    State(season_pick, 'value'),
    State(date_range, 'start_date'),
    State(date_range, 'end_date'),
    State(base_sections, 'value'),
    State(top_n_input, 'value'),
    groups=ROLES,
    prevent_initial_call=True,
)
def _preview_image(n_clicks, ptype, month, season, d_start, d_end, sections, top_n):
    if not n_clicks:
        raise dash.exceptions.PreventUpdate
    report = _report(ptype, month, season, (d_start, d_end), sections, [], top_n)
    png = util.report_image.generate_png(report) if report else None
    if not png:
        return dbc.Alert('No image to preview (select Top trainers or Top decks, for a period with badges).',
                         color='warning')
    return html.Img(src=f'data:image/png;base64,{base64.b64encode(png).decode()}',
                    style={'maxWidth': '100%'})


@dash_auth.protected_callback(
    Output(status, 'children'),
    Input(send_btn, 'n_clicks'),
    State(draft_box, 'value'),
    State(include_image, 'value'),
    State(period_type, 'value'),
    State(month_pick, 'value'),
    State(season_pick, 'value'),
    State(date_range, 'start_date'),
    State(date_range, 'end_date'),
    State(base_sections, 'value'),
    State(top_n_input, 'value'),
    groups=ROLES,
    running=[(Output(send_btn, 'disabled'), True, False)],
    prevent_initial_call=True,
)
def _send(n_clicks, draft, with_image, ptype, month, season, d_start, d_end, sections, top_n):
    if not n_clicks:
        raise dash.exceptions.PreventUpdate
    messages = util.reports.split_draft(draft)
    if not messages:
        return dbc.Alert('The draft is empty.', color='danger')

    notes = []
    image = None
    if with_image:
        report = _report(ptype, month, season, (d_start, d_end), sections, [], top_n)
        image = util.report_image.generate_png(report) if report else None
        if image is None:
            notes.append('The image could not be generated, so it was left out.')

    logger.info('%s posting recap to Discord: %d message(s), image=%s',
                util.auth.current_username(), len(messages), bool(image))
    results = util.discord.post_report(messages, image)
    sent = sum(1 for ok, _ in results if ok)
    failed = [detail for ok, detail in results if not ok]
    if failed or sent < len(messages):
        return dbc.Alert(
            f'Sent {sent} of {len(messages)} message(s). Error: {failed[0] if failed else "unknown"}',
            color='danger')
    return dbc.Alert(f'Posted {sent} message(s) to Discord. ' + ' '.join(notes), color='success')
