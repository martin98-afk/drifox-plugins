"""仅业务子进程持有模型。鼠标位置是画布逻辑坐标。"""

from .game_logic import BreakoutGame, GameState

game = None
last_motion = -1


def dispatch(command):
    global game, last_motion
    op, *args = command
    if op == "init":
        game = BreakoutGame(*args)
    elif op == "pause" and game.state == GameState.PLAYING:
        game.state = GameState.PAUSED
    elif op == "start" and game.state == GameState.PAUSED:
        game.state = GameState.PLAYING
    elif op == "start" and game.state == GameState.READY:
        game.launch_ball()
    elif op == "reset":
        game.reset()
    elif op == "tick" and game.state == GameState.PLAYING:
        motion, position, keys = args
        if position is not None and motion > last_motion:
            last_motion = motion
            game.set_paddle_position(position)
        for key in keys:
            game.move_paddle(key)
        game.update()
    state = game.get_state()
    state["state"] = game.state.value
    state["motion"] = last_motion
    return state
