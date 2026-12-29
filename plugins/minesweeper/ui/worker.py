"""只返回变化的格子与状态栏所需数据。"""

from .game_logic import GameState, MinesweeperGame

game = None


def dispatch(command):
    global game
    op, *args = command
    if op == "new":
        game = MinesweeperGame(*args)
        return
    if game.state in (GameState.WON, GameState.LOST):
        return
    if op == "flag":
        game.toggle_flag(*args)
        coords = [args]
    elif game.get_cell(*args)["state"].value == "revealed":
        coords = game.chord(*args)
    else:
        coords = game.reveal(*args)["changed"]
    cells = []
    for x, y, *_ in coords:
        cell = game.get_cell(x, y)
        cells.append([x, y, cell["value"], cell["state"].value, cell["is_mine"]])
    return dict(cells=cells, ready=game._initialized, flags=game.flag_count, state=game.state.value)
