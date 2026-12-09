BANK TRACKER BOT - SETUP GUIDE
==============================

WHAT IT DOES
------------
A Telegram bot that tracks deposits and withdrawals and always holds a running
balance. Every transaction can have a note. The balance is saved to a file, so
it survives restarts.


HOW TO USE IT (in the chat)
---------------------------
Add money:
  deposit 500 poker night       (or  +500 poker night   or  /dep 500 poker night)
Take money:
  withdraw 200 payout           (or  -200 payout        or  /wd 200 payout)

The note at the end is optional.

Other commands:
  /balance      show the current balance
  /history 20   show the last 20 transactions (default 10)
  /undo         remove the last transaction
  /start        help

Every entry replies with the amount, the note, and the new balance.


SETUP (same flow as the other bot)
----------------------------------
1. NEW BOT: message @BotFather, send /newbot, copy the token. Add this bot to the chat.

2. NEW REPO: make a PRIVATE GitHub repo, upload the files from this folder
   (main.py, requirements.txt, Dockerfile, README.txt).

3. RAILWAY: New Project -> Deploy from GitHub repo -> pick the repo.
   Add these Variables:
     TELEGRAM_BOT_TOKEN = your new bot's token
     ALLOWED_CHAT_IDS   = the chat's ID (so everyone in that chat can use it)
          -- to get it: once the bot is in the chat and running, you can also just
             set ALLOWED_USER_IDS to your own ID first, send /start, then switch.
             Or add ALLOWED_USER_IDS = your numeric ID (from @userinfobot) to start.
     CURRENCY           = $   (optional)
   Set at least one of ALLOWED_CHAT_IDS or ALLOWED_USER_IDS.

4. VOLUME: Settings -> add a Volume mounted at  /app/data
   (this is where the balance is stored; without it, a redeploy resets to $0).

5. Deploy. Check the logs for "Bank bot running", then send /start in the chat.


NOTES
-----
- In a group, plain text like "deposit 500" only reaches the bot if you turn OFF
  Group Privacy in @BotFather (then remove and re-add the bot). Otherwise use the
  slash commands: /dep 500 note, /wd 200 note.
- Negative balances are allowed (it just tracks the math).
- /undo reverses the most recent entry if you fat-finger one.
