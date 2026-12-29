"""拖影归原生视图，落牌判定和牌堆状态归当前视图的工作进程。"""

from collections import deque
from copy import deepcopy
from dataclasses import asdict

from .game_logic import Board, SUITS

board = Board()
history = deque(maxlen=32)


def dispatch(command):
    global board
    op, *args = command
    before = deepcopy(board) if op in ("draw", "up", "move") else None
    if op == "new":
        history.clear()
        board.new_game()
    elif op == "undo":
        if not history:
            return None
        board = history.pop()
    elif op == "draw":
        if board.draw() == "empty":
            return None
    elif op == "up":
        if not board.move_to_foundation(tuple(args[0]))["ok"]:
            return None
    elif op == "move":
        if not board.move_to_tableau(tuple(args[0]), args[1])["ok"]:
            return None
    if before is not None:
        history.append(before)
    stock = board.stock_cards()
    waste = board.waste_top()
    return dict(
        stock=asdict(stock[-1]) if stock else None,
        waste=asdict(waste) if waste else None,
        tops={s: asdict(c) for s in SUITS if (c := board.foundation_top(s))},
        piles=[[asdict(tc) for tc in board.tableau_col(col)] for col in range(board.TABLEAU_COLS)],
        moves=board.moves,
        can_undo=bool(history),
        won=board.is_won,
    )
