# Game Zone - all-in-one Telegram game bot

Only inline buttons are used (no keyboard buttons).

## Games and commands
| Command | Game |
|---|---|
| /xo | Tic-Tac-Toe (friend or bot) |
| /connect4 | Connect Four (friend or bot) |
| /rps | Rock Paper Scissors, first to 3 |
| /rpsls | Rock Paper Scissors Lizard Spock |
| /memory | Memory Match (friend or bot) |
| /hangman | Hangman (everyone guesses together) |
| /mines | Minesweeper (everyone plays together) |
| /dice /dart /basket /football /bowling /slot | Emoji throw, result printed, duel option |
| /coin | Heads or tails, duel option |
| /games | Menu with all games |
| /top | Leaderboard (wins against friends) |

## 1. Create the bot (@BotFather)
1. /newbot, choose a name and username, copy the token.
2. /setinline, pick your bot, send a placeholder such as `Choose a game...`
   (required to play inside a friend's chat).

## 2. Upload to GitHub
Create a new repository and upload all these files to its root.
Never upload your real token.

## 3. Deploy on Render
1. New > Web Service, connect the repository.
2. Runtime: Python 3. Build command: `pip install -r requirements.txt`
   Start command: `python bot.py`. Instance type: Free.
3. Add environment variable `BOT_TOKEN` = your token.
4. Deploy. The log should say `running with webhook`.

(Or use New > Blueprint, which reads render.yaml and asks for BOT_TOKEN.)

## How to play
- Bot's own chat: /games
- Friend's DM: type `@YourBotUsername ` (with a space), pick a game. Your friend taps Join.
- Group: add the bot (admin is fine) and send /xo, /dice, etc.

## Limits
- In a friend's DM (inline mode) dice, darts and similar show the result as text.
  The animated emoji works in the bot's chat and in groups where the bot is added.
- Render Free sleeps after 15 minutes without incoming requests. The next tap or
  command wakes it, which takes about a minute.
- Running games are held in memory, and the leaderboard in a local file. Both are
  lost when the service sleeps (games), restarts or redeploys (both).
- Free hours are shared by all free services in your Render workspace.

## Run on your own computer
    pip install -r requirements.txt
    BOT_TOKEN=your-token python bot.py

## Premium emoji
Needs Telegram Premium on the bot owner's account. Put one or more emoji set names
(the end of t.me/addemoji/NAME) in the Render variable `EMOJI_SETS`, separated by commas.
