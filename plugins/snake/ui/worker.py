"""在子进程串行更新模型，界面只接收绘图数据。"""

from .game_logic import SnakeGame, GameState, Direction

game = None


def dispatch(command):
    global game
    op, *args = command
    if op == "init":
        game = SnakeGame(*args)
    elif op == "restart" or (op == "pause" and game.state in (GameState.WON, GameState.LOST)):
        game.reset()
        game.start()
    elif op == "suspend" and game.state == GameState.PLAYING:
        game.pause()
    elif op == "pause":
        if game.state == GameState.READY:
            game.start()
        else:
            game.pause()
    elif op == "turn":
        if game.state == GameState.READY:
            game.start()
        game.set_direction(Direction[args[0]])
    elif op == "tick" and game.state == GameState.PLAYING:
        game.tick()
    state = game.get_state()
    state.pop("collision")
    state["state"] = game.state.value
    return state
