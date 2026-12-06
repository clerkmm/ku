"""Game logic. Each board game is a class with join/move/render."""
import random

from tg import btn

BOT = {"id": 0, "name": "🤖 Bot"}


def mention(p):
    """Clickable name that notifies the player."""
    if not p["id"]:
        return p["name"]
    return f'<a href="tg://user?id={p["id"]}">{p["name"]}</a>'


class Game:
    code = ""
    title = ""
    solo = False      # no lobby; anyone can play
    vs_bot = True     # offers "Play vs Bot"

    def __init__(self, host):
        self.players = [host]
        self.started = self.solo
        self.over = False
        self.winner = None   # player index, or -1 for draw
        self.turn = 0
        self.setup()

    def setup(self):
        pass

    def start(self, opponent):
        self.players.append(opponent)
        self.started = True

    def index_of(self, uid):
        for i, p in enumerate(self.players):
            if p["id"] == uid:
                return i
        return None

    def finish(self, winner):
        self.over = True
        self.winner = winner

    def result_line(self):
        if self.winner == -1:
            return "🤝 It's a draw!"
        return f"🏆 <b>{mention(self.players[self.winner])}</b> wins!"

    # Return an error string to show as a popup, or None if the move was accepted.
    def move(self, user, arg):
        raise NotImplementedError

    def check_turn(self, user):
        i = self.index_of(user["id"])
        if i is None:
            return "You are not in this game."
        if i != self.turn:
            return "Wait for your turn!"
        return None


class TicTacToe(Game):
    code, title = "xo", "❌⭕ Tic-Tac-Toe"
    LINES = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]
    MARK = ["❌", "⭕"]

    def setup(self):
        self.board = [None] * 9

    def won(self, who):
        return any(all(self.board[i] == who for i in line) for line in self.LINES)

    def place(self, cell, who):
        self.board[cell] = who
        if self.won(who):
            self.finish(who)
        elif None not in self.board:
            self.finish(-1)
        else:
            self.turn = 1 - who

    def minimax(self, who):
        """Score of the position for the player about to move."""
        if self.won(1 - who):
            return -1
        free = [i for i in range(9) if self.board[i] is None]
        if not free:
            return 0
        best = -2
        for i in free:
            self.board[i] = who
            best = max(best, -self.minimax(1 - who))
            self.board[i] = None
        return best

    def bot_cell(self):
        free = [i for i in range(9) if self.board[i] is None]
        if random.random() < 0.25:      # leave the human a chance
            return random.choice(free)
        scored = []
        for i in free:
            self.board[i] = 1
            scored.append((-self.minimax(0), random.random(), i))
            self.board[i] = None
        return max(scored)[2]

    def move(self, user, arg):
        err = self.check_turn(user)
        if err:
            return err
        cell = int(arg)
        if not 0 <= cell < 9 or self.board[cell] is not None:
            return "That square is taken."
        self.place(cell, self.turn)
        if not self.over and self.players[self.turn]["id"] == 0:
            self.place(self.bot_cell(), 1)

    def render(self):
        a, b = self.players
        text = f"❌ {a['name']}  vs  ⭕ {b['name']}\n\n"
        text += self.result_line() if self.over else f"🎯 Turn: {self.MARK[self.turn]} <b>{self.players[self.turn]['name']}</b>"
        cells = ["▫️" if v is None else self.MARK[v] for v in self.board]
        rows = [[btn(cells[r * 3 + c], f"m|{r * 3 + c}") for c in range(3)] for r in range(3)]
        return text, rows


class ConnectFour(Game):
    code, title = "c4", "🔴🟡 Connect Four"
    DISC = ["🔴", "🟡"]

    def setup(self):
        self.grid = [[None] * 7 for _ in range(6)]

    def row_for(self, col):
        for r in range(5, -1, -1):
            if self.grid[r][col] is None:
                return r
        return None

    def wins_at(self, r, c, who):
        for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
            count = 1
            for s in (1, -1):
                y, x = r + dr * s, c + dc * s
                while 0 <= y < 6 and 0 <= x < 7 and self.grid[y][x] == who:
                    count, y, x = count + 1, y + dr * s, x + dc * s
            if count >= 4:
                return True
        return False

    def drop(self, col, who):
        r = self.row_for(col)
        self.grid[r][col] = who
        if self.wins_at(r, col, who):
            self.finish(who)
        elif all(v is not None for v in self.grid[0]):
            self.finish(-1)
        else:
            self.turn = 1 - who

    def bot_col(self):
        free = [c for c in range(7) if self.row_for(c) is not None]
        for who in (1, 0):  # win if possible, otherwise block
            for c in free:
                r = self.row_for(c)
                self.grid[r][c] = who
                hit = self.wins_at(r, c, who)
                self.grid[r][c] = None
                if hit:
                    return c
        return random.choices(free, weights=[4 - abs(3 - c) for c in free])[0]

    def move(self, user, arg):
        err = self.check_turn(user)
        if err:
            return err
        col = int(arg)
        if not 0 <= col < 7 or self.row_for(col) is None:
            return "That column is full."
        self.drop(col, self.turn)
        if not self.over and self.players[self.turn]["id"] == 0:
            self.drop(self.bot_col(), 1)

    def render(self):
        a, b = self.players
        board = "\n".join("".join("⚪" if v is None else self.DISC[v] for v in row) for row in self.grid)
        text = f"🔴 {a['name']}  vs  🟡 {b['name']}\n\n{board}\n1️⃣2️⃣3️⃣4️⃣5️⃣6️⃣7️⃣\n\n"
        text += self.result_line() if self.over else f"🎯 Turn: {self.DISC[self.turn]} <b>{self.players[self.turn]['name']}</b>"
        rows = [] if self.over else [[btn(str(c + 1), f"m|{c}") for c in range(7)]]
        return text, rows


class RockPaperScissors(Game):
    code, title = "rps", "✊✋✌️ Rock Paper Scissors"
    ICON = {"r": "✊", "p": "✋", "s": "✌️"}
    BEATS = {"r": "s", "p": "r", "s": "p"}
    TARGET = 3

    def setup(self):
        self.picks = [None, None]
        self.score = [0, 0]
        self.last = ""

    def beats(self, a, b):
        return b in self.BEATS[a]

    def move(self, user, arg):
        i = self.index_of(user["id"])
        if i is None:
            return "You are not in this game."
        if arg not in self.ICON:
            return "Unknown choice."
        if self.picks[i]:
            return "You already chose. Waiting for the other player."
        self.picks[i] = arg
        if self.players[1]["id"] == 0:
            self.picks[1] = random.choice(list(self.ICON))
        if all(self.picks):
            a, b = self.picks
            self.last = f"{self.ICON[a]}  vs  {self.ICON[b]} → "
            if a == b:
                self.last += "tie"
            else:
                w = 0 if self.beats(a, b) else 1
                self.score[w] += 1
                self.last += f"{mention(self.players[w])} scores"
                if self.score[w] >= self.TARGET:
                    self.finish(w)
            self.picks = [None, None]

    def render(self):
        a, b = self.players
        text = f"{a['name']} <b>{self.score[0]} : {self.score[1]}</b> {b['name']}\nFirst to {self.TARGET} wins.\n"
        if self.last:
            text += f"\nLast round: {self.last}\n"
        if self.over:
            return text + "\n" + self.result_line(), []
        for i, p in enumerate(self.players):
            if p["id"]:
                text += f"\n{'✅' if self.picks[i] else '⏳'} {p['name']}"
        keys = [btn(v, f"m|{k}") for k, v in self.ICON.items()]
        return text, [keys[i:i + 3] for i in range(0, len(keys), 3)]


class LizardSpock(RockPaperScissors):
    code, title = "rpsls", "🦎🖖 Rock Paper Scissors Lizard Spock"
    ICON = {"r": "✊", "p": "✋", "s": "✌️", "l": "🦎", "k": "🖖"}
    BEATS = {"r": "sl", "p": "rk", "s": "pl", "l": "pk", "k": "rs"}


class Hangman(Game):
    code, title = "hang", "🔤 Hangman"
    solo, vs_bot = True, False
    WORDS = ("python telegram gaming planet rocket guitar monkey castle dragon pirate jungle "
             "window bottle camera doctor island pencil rabbit school summer winter tiger "
             "banana orange keyboard football diamond library mountain elephant umbrella "
             "computer festival kangaroo sandwich treasure volcano whistle journey").split()
    LIVES = 6

    def setup(self):
        self.word = random.choice(self.WORDS).upper()
        self.used = set()

    def wrong(self):
        return [c for c in self.used if c not in self.word]

    def move(self, user, arg):
        if len(arg) != 1 or not "A" <= arg <= "Z" or arg in self.used:
            return "Already used."
        self.used.add(arg)
        if all(c in self.used for c in self.word):
            self.over = True
        elif len(self.wrong()) >= self.LIVES:
            self.over = True

    def render(self):
        shown = " ".join(c if c in self.used else "_" for c in self.word)
        left = self.LIVES - len(self.wrong())
        text = f"💬 Anyone can guess a letter!\n\n<code>{shown}</code>\n\n{'❤️' * left}{'🖤' * (self.LIVES - left)}"
        if self.over:
            text += "\n\n🎉 You solved it!" if left else f"\n\n💀 The word was <b>{self.word}</b>"
            return text, []
        keys = [btn("·" if c in self.used else c, f"m|{c}") for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]
        return text, [keys[i:i + 7] for i in range(0, 26, 7)]


class Memory(Game):
    code, title = "mem", "🧠 Memory Match"

    def setup(self):
        self.cards = ["🍎", "🍌", "🍇", "🍓", "🍉", "🥝", "🍒", "🍍"] * 2
        random.shuffle(self.cards)
        self.found = set()
        self.open = []
        self.score = [0, 0]
        self.seen = {}  # cards the bot has seen

    def flip(self, cell):
        if len(self.open) == 2:   # hide the previous miss
            self.open = []
        self.open.append(cell)
        self.seen[cell] = self.cards[cell]
        if len(self.open) < 2:
            return
        a, b = self.open
        if self.cards[a] == self.cards[b]:
            self.found.update(self.open)
            self.open = []
            self.score[self.turn] += 1
            if len(self.found) == 16:
                x, y = self.score
                self.finish(-1 if x == y else (0 if x > y else 1))
        else:
            self.turn = 1 - self.turn

    def bot_turn(self):
        while not self.over and self.turn == 1:
            hidden = [i for i in range(16) if i not in self.found]
            known = [i for i in hidden if i in self.seen]
            pair = next(((a, b) for a in known for b in known if a < b and self.cards[a] == self.cards[b]), None)
            if pair and random.random() < 0.6:
                a, b = pair
            else:
                a, b = random.sample(hidden, 2)
            self.open = []
            self.flip(a)
            self.flip(b)

    def move(self, user, arg):
        err = self.check_turn(user)
        if err:
            return err
        cell = int(arg)
        if not 0 <= cell < 16 or cell in self.found or (len(self.open) == 1 and cell in self.open):
            return "Pick a hidden card."
        self.flip(cell)
        if self.players[1]["id"] == 0 and self.turn == 1:
            mine = list(self.open)
            self.bot_turn()
            # keep the human's missed pair visible
            self.open = [c for c in mine if c not in self.found]

    def render(self):
        a, b = self.players
        text = f"{a['name']} <b>{self.score[0]} : {self.score[1]}</b> {b['name']}\n\n"
        text += self.result_line() if self.over else f"🎯 Turn: <b>{self.players[self.turn]['name']}</b>"
        face = [self.cards[i] if (i in self.found or i in self.open) else "❔" for i in range(16)]
        rows = [[btn(face[r * 4 + c], f"m|{r * 4 + c}") for c in range(4)] for r in range(4)]
        return text, rows


class Mines(Game):
    code, title = "mine", "💣 Minesweeper"
    solo, vs_bot = True, False
    SIZE, COUNT = 6, 6
    NUM = ["▫️", "1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣"]

    def setup(self):
        self.mines = None
        self.opened = set()
        self.boom = False

    def around(self, i):
        r, c = divmod(i, self.SIZE)
        return [y * self.SIZE + x for y in range(r - 1, r + 2) for x in range(c - 1, c + 2)
                if 0 <= y < self.SIZE and 0 <= x < self.SIZE and (y, x) != (r, c)]

    def move(self, user, arg):
        i, total = int(arg), self.SIZE ** 2
        if not 0 <= i < total or i in self.opened:
            return "Already open."
        if self.mines is None:  # first tap is always safe
            self.mines = set(random.sample([x for x in range(total) if x != i], self.COUNT))
        if i in self.mines:
            self.boom = self.over = True
            return None
        stack = [i]
        while stack:
            x = stack.pop()
            if x in self.opened:
                continue
            self.opened.add(x)
            if not any(n in self.mines for n in self.around(x)):
                stack.extend(self.around(x))
        if len(self.opened) == total - self.COUNT:
            self.over = True

    def render(self):
        text = f"💣 {self.COUNT} mines are hidden. Anyone can tap."
        if self.over:
            text = "💥 BOOM! You hit a mine." if self.boom else "🎉 Field cleared!"

        def face(i):
            if i in self.opened:
                return self.NUM[sum(n in self.mines for n in self.around(i))]
            if self.over and i in self.mines:
                return "💣"
            return "🟦"
        n = self.SIZE
        return text, [[btn(face(r * n + c), f"m|{r * n + c}") for c in range(n)] for r in range(n)]


BOARD_GAMES = {g.code: g for g in (TicTacToe, ConnectFour, RockPaperScissors, LizardSpock, Memory, Hangman, Mines)}

# code: (Telegram dice emoji, title, highest value)
THROWS = {
    "dice": ("🎲", "🎲 Dice", 6),
    "dart": ("🎯", "🎯 Darts", 6),
    "bask": ("🏀", "🏀 Basketball", 5),
    "foot": ("⚽", "⚽ Football", 5),
    "bowl": ("🎳", "🎳 Bowling", 6),
    "slot": ("🎰", "🎰 Slots", 64),
}


def reels(value):
    symbols = ["BAR", "🍇", "🍋", "7️⃣"]
    v = value - 1
    return [symbols[v % 4], symbols[v // 4 % 4], symbols[v // 16 % 4]]


def throw_score(code, value):
    """Points used to compare two players in a duel."""
    if code == "slot":
        r = reels(value)
        same = max(r.count(s) for s in r)
        return 100 if value == 64 else {3: 50, 2: 10, 1: 0}[same]
    return value


def describe(code, value):
    if code == "dice":
        return f"You rolled <b>{value}</b>"
    if code == "dart":
        words = ["Missed the board", "Outer ring", "Third ring", "Second ring", "Close to the centre", "BULLSEYE!"]
        return f"<b>{words[value - 1]}</b> ({value}/6)"
    if code == "bask":
        return f"<b>{'SCORE!' if value >= 4 else 'Missed'}</b> ({value}/5)"
    if code == "foot":
        return f"<b>{'GOAL!' if value >= 3 else 'No goal'}</b> ({value}/5)"
    if code == "bowl":
        pins = [0, 1, 3, 4, 5, 6][value - 1]
        return "<b>STRIKE!</b>" if value == 6 else f"<b>{pins} of 6</b> pins down"
    line = " | ".join(reels(value))
    extra = " — JACKPOT!" if value == 64 else (" — three of a kind!" if len(set(reels(value))) == 1 else "")
    return f"<b>{line}</b>{extra}"
