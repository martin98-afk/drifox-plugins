"""状态和移动计算只存在于当前卡片的独立工作进程中。"""

from collections import deque

from .game_logic import Direction, Game2048

game = Game2048()
history = deque(maxlen=32)


def dispatch(command):
    op, *args = command
    if op == "move":
        before = game._build_result(False)
        result = game.move(Direction(args[0]))
        if result["moved"]:
            history.append(before)
    else:
        if op == "undo":
            if history:
                last = history.pop()
                game.restore_snapshot(dict(grid=last["grid"], score=last["score"], best=game.best_score,
                                           won=last["won"], over=last["game_over"]))
        elif op == "restore":
            if not game.restore_snapshot(args[0]):
                raise ValueError("无效存档")
            history.clear()
        else:
            game.init()
            history.clear()
        result = game._build_result(False)
    result["can_undo"] = bool(history)
    return result
