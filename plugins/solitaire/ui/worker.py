"""拖影归原生视图，落牌判定和牌堆状态归当前视图的工作进程。"""

from dataclasses import asdict

from .game_logic import Board, SUITS

board = Board()


def dispatch(command):
    op, *args = command
    if op == "new":
        board.new_game()
    elif op == "draw":
        board.draw()
    elif op == "up":
        if not board.move_to_foundation(tuple(args[0]))["ok"]:
            return None
    elif op == "move":
        if not board.move_to_tableau(tuple(args[0]), args[1])["ok"]:
            return None
    stock = board.stock_cards()
    waste = board.waste_top()
    return dict(
        stock=asdict(stock[-1]) if stock else None,
        waste=asdict(waste) if waste else None,
        tops={s: asdict(c) for s in SUITS if (c := board.foundation_top(s))},
        piles=[[asdict(tc) for tc in board.tableau_col(col)] for col in range(board.TABLEAU_COLS)],
        moves=board.moves,
        won=board.is_won,
    )
