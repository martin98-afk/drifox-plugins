"""状态和移动计算只存在于当前卡片的独立工作进程中。"""

from .game_logic import Direction, Game2048

game = Game2048()


def dispatch(command):
    op, *args = command
    if op == "move":
        return game.move(Direction(args[0]))
    if op == "restore":
        if not game.restore_snapshot(args[0]):
            raise ValueError("无效存档")
    else:
        game.init()
    return game._build_result(False)
