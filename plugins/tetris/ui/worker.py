"""复用原有棋盘投影，在业务进程内计算当前状态和落点。"""

from .game_logic import TetrisGame, GameState, TETROMINOES

game = TetrisGame(width=10, height=20)
game.reset()


def _calc_ghost(current, board):
    """计算幽灵方块位置（当前方块下落到底部的位置）"""
    ghost = {
        "type": current["type"],
        "rotation": current["rotation"],
        "x": current["x"],
        "y": current["y"],
    }
    width = game.width
    height = game.height

    def collides(p: dict) -> bool:
        for cx, cy in game._get_cells(p):
            if cx < 0 or cx >= width or cy >= height:
                return True
            if cy >= 0 and board[cx][cy] is not None:
                return True
        return False

    while not collides(ghost):
        ghost["y"] += 1
    ghost["y"] -= 1
    return ghost if ghost["y"] != current["y"] else None


def dispatch(command):
    result = None
    if command == "suspend":
        if game.state == GameState.PLAYING:
            game.pause()
    elif command == "toggle":
        if game.state == GameState.GAME_OVER:
            game.reset()
        if game.state == GameState.READY:
            game.start()
        else:
            game.pause()
    elif command != "init" and game.state == GameState.PLAYING:
        result = {
            "tick": game.tick,
            "left": game.move_left,
            "right": game.move_right,
            "rotate": game.rotate,
            "soft": game.soft_drop,
            "hard": game.hard_drop,
        }[command]()
    board = game.get_board()
    current = game.get_current_piece()

    # 计算幽灵方块
    ghost_cells = []
    if current and game.state == GameState.PLAYING:
        ghost = _calc_ghost(current, board)
        if ghost:
            ghost_cells = game._get_cells(ghost)

    # 注入当前方块的绝对坐标
    display_current = None
    if current:
        cells = game._get_current_cells()
        color = TETROMINOES.get(current["type"], {}).get("color", "#fff")
        display_current = {
            "type": current["type"],
            "rotation": current["rotation"],
            "x": current["x"],
            "y": current["y"],
            "cells": cells,
            "color": color,
        }

    next_piece = TETROMINOES.get(game.get_next_piece())
    preview = [next_piece["shapes"][0], next_piece["color"]] if next_piece else None
    return dict(
        board=board,
        current=display_current,
        ghost=ghost_cells,
        preview=preview,
        state=game.state.value,
        interval=game.get_drop_interval(),
        stats=[game.score, game.level, game.lines_cleared],
        cleared=result.get("cleared_rows", []) if isinstance(result, dict) else [],
    )
