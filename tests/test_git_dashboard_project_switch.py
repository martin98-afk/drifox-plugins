"""State handoff guard; actual QThread/Git and widget regressions are in packed QA."""
import ast
from pathlib import Path
from types import SimpleNamespace


SOURCE = Path(__file__).resolve().parents[1] / 'plugins/git-dashboard/ui/cards.py'


def methods(*names):
    tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
    card = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'GitDashboardCard')
    funcs = [node for node in card.body if isinstance(node, ast.FunctionDef) and node.name in names]
    namespace = {}
    exec(compile(ast.Module(body=funcs, type_ignores=[]), str(SOURCE), 'exec'), namespace)
    return [namespace[name] for name in names]


def test_old_worker_cannot_display_previous_repo():
    loaded, finish = methods('_on_data_loaded', '_on_worker_finished')
    calls = []
    button = SimpleNamespace(setEnabled=lambda value: calls.append(('enabled', value)))
    card = SimpleNamespace(_loading_root='A', _context={'project_root': 'B'}, _loading=True,
                           _data=None, _thread=object(), _worker=object(), _refresh_btn=button,
                           _refresh_data=lambda: calls.append(('refresh', 'B')))
    loaded(card, {'header': {'repo_name': 'A'}})
    assert card._data is None
    finish(card)
    assert card._thread is None and card._worker is None and not card._loading
    assert calls == [('enabled', True), ('refresh', 'B')]


def test_only_latest_root_is_requested_after_finished():
    _, finish = methods('_on_data_loaded', '_on_worker_finished')
    calls = []
    card = SimpleNamespace(_loading_root='A', _context={'project_root': 'A'}, _loading=True,
                           _thread=object(), _worker=object(),
                           _refresh_btn=SimpleNamespace(setEnabled=lambda _: None),
                           _refresh_data=lambda: calls.append('unexpected'))
    finish(card)
    assert not calls and not card._loading
