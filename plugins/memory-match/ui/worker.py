"""牌面和配对状态只由业务进程维护。"""

from .game_logic import GameState, MemoryMatchGame

game = None


def dispatch(command):
    global game
    op, *args = command
    if op == "new":
        game = MemoryMatchGame(*args)
        game.start()
    elif op == "back":
        game.flip_back_pair(*args)
    elif op == "flip" and game.state not in (GameState.WON, GameState.WAITING):
        result = game.flip(*args)
        result["state"] = game.state.value
        result["changed"] = [[r, c, face, state.value, matched] for r, c, face, state, matched in result["changed"]]
        result.update(moves=game.moves, pairs=game.matched_pairs, total=game.total_pairs)
        return result
