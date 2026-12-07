"""Admin tool for removing (and restoring) events and badges.

Removal is a soft delete -- see util.removal. The record stays in its data
file flagged ``removed`` and simply stops showing up anywhere on the site, so
a duplicate or mistaken entry can be taken off the boards without any risk of
losing data, and brought back if it was removed by mistake.
"""
import dash
import dash_auth
import dash_bootstrap_components as dbc
from dash import html, dcc, Output, Input, State

import components.layout_access_control
import util.removal

ROLES = ['admin']

dash.register_page(
    __name__,
    path='/admin/remove',
    name='Remove Events',
)

PREFIX = 'remove'
live_select = f'{PREFIX}-live-select'
remove_btn = f'{PREFIX}-remove-btn'
confirm = f'{PREFIX}-confirm'
removed_select = f'{PREFIX}-removed-select'
restore_btn = f'{PREFIX}-restore-btn'
status = f'{PREFIX}-status'


def _options(removed):
    return [
        {'label': entry['label'], 'value': entry['key']}
        for entry in util.removal.list_records(removed=removed)
    ]


@components.layout_access_control.enforce_roles(ROLES)
def layout(**kwargs):
    remove_card = dbc.Card(dbc.CardBody([
        html.H5('Remove an event or badge', className='card-title'),
        html.P(
            'Takes it off every leaderboard, gallery and recap. Nothing is '
            'deleted -- it stays in the data file marked as removed and can be '
            'restored below. Discord posts already sent are not touched.',
            className='text-muted small',
        ),
        dcc.Dropdown(id=live_select, options=_options(removed=False),
                     placeholder='Search by date, store or author…'),
        dbc.Button([html.I(className='fas fa-trash me-1'), 'Remove'],
                   id=remove_btn, color='danger', class_name='mt-3', disabled=True),
        dcc.ConfirmDialog(id=confirm),
    ]), class_name='mb-3')

    restore_card = dbc.Card(dbc.CardBody([
        html.H5('Removed', className='card-title'),
        html.P('Put a removed event or badge back on the boards.',
               className='text-muted small'),
        dcc.Dropdown(id=removed_select, options=_options(removed=True),
                     placeholder='Select a removed record…'),
        dbc.Button([html.I(className='fas fa-rotate-left me-1'), 'Restore'],
                   id=restore_btn, color='secondary', class_name='mt-3', disabled=True),
    ]))

    return dbc.Container([
        html.H2('Remove Events'),
        html.Div(id=status),
        remove_card,
        restore_card,
        html.Div(style={'marginBottom': '256px'}),
    ], fluid=True)


@dash_auth.protected_callback(
    Output(remove_btn, 'disabled'),
    Input(live_select, 'value'),
    groups=ROLES,
)
def _toggle_remove(value):
    return not value


@dash_auth.protected_callback(
    Output(restore_btn, 'disabled'),
    Input(removed_select, 'value'),
    groups=ROLES,
)
def _toggle_restore(value):
    return not value


@dash_auth.protected_callback(
    Output(confirm, 'displayed'),
    Output(confirm, 'message'),
    Input(remove_btn, 'n_clicks'),
    State(live_select, 'value'),
    State(live_select, 'options'),
    groups=ROLES,
    prevent_initial_call=True,
)
def _ask_confirm(n_clicks, key, options):
    if not n_clicks or not key:
        raise dash.exceptions.PreventUpdate
    label = next((o['label'] for o in options or [] if o['value'] == key), key)
    return True, f'Remove this from the boards?\n\n{label}\n\nIt can be restored later.'


@dash_auth.protected_callback(
    Output(status, 'children'),
    Output(live_select, 'options'),
    Output(live_select, 'value'),
    Output(removed_select, 'options'),
    Output(removed_select, 'value'),
    Input(confirm, 'submit_n_clicks'),
    Input(restore_btn, 'n_clicks'),
    State(live_select, 'value'),
    State(removed_select, 'value'),
    groups=ROLES,
    prevent_initial_call=True,
)
def _apply(confirmed, restore_clicks, live_key, removed_key):
    trigger = dash.ctx.triggered_id
    if trigger == confirm and confirmed and live_key:
        record = util.removal.set_removed(live_key, removed=True)
        verb = 'Removed'
    elif trigger == restore_btn and restore_clicks and removed_key:
        record = util.removal.set_removed(removed_key, removed=False)
        verb = 'Restored'
    else:
        raise dash.exceptions.PreventUpdate

    if record is None:
        alert = dbc.Alert('Could not find that record -- reload the page and try again.',
                          color='danger', dismissable=True)
    else:
        alert = dbc.Alert(f"{verb}: {record.get('store', '?')} on {record.get('date', '?')}.",
                          color='success', dismissable=True)
    return alert, _options(removed=False), None, _options(removed=True), None
