"""Bank tracker Telegram bot.

Tracks deposits and withdrawals and always holds a running balance. Each transaction can carry a note.
Data persists to a JSON file so the balance survives restarts.

Messages it understands (in a group, use the slash commands; plain text needs Group Privacy off in BotFather):
  deposit 500 note here      +500 note here      /dep 500 note here
  withdraw 200 note here      -200 note here      /wd 200 note here
  /balance                   current balance
  /history [n]               last n transactions (default 10)
  /undo                      remove the last transaction
  /chatid                    show this chat's ID (for ALLOWED_CHAT_IDS)
  /start or /help            how to use it

Env vars:
  TELEGRAM_BOT_TOKEN   required (from @BotFather)
  ALLOWED_USER_IDS     optional, comma-separated numeric Telegram user IDs
  ALLOWED_CHAT_IDS     optional, comma-separated chat IDs (anyone in those chats can use it)
                       (set at least one of the two, or the bot refuses to start)
  DATA_DIR             where ledger.json is stored (default ./data; mount a Railway volume here)
  CURRENCY             currency symbol, default $
"""

import json
import logging
import os
import re
from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("bank")

CURRENCY = os.getenv("CURRENCY", "$")
DATA_DIR = os.getenv("DATA_DIR", "./data")
TZ = os.getenv("TIMEZONE", "America/Chicago")
LEDGER_PATH = os.path.join(DATA_DIR, "ledger.json")

DEPOSIT_WORDS = {"deposit", "dep", "d", "in", "add", "credit", "received"}
WITHDRAW_WORDS = {"withdraw", "withdrawal", "wd", "w", "out", "cash", "debit", "paid"}


def money(x: float) -> str:
    return f"{CURRENCY}{x:,.2f}"


@dataclass
class Tx:
    ts: str          # ISO timestamp (UTC)
    user: str        # who entered it
    kind: str        # "deposit" or "withdrawal"
    amount: float    # positive dollars
    note: str        # optional
    balance_after: float

    def when(self) -> str:
        try:
            dt = datetime.fromisoformat(self.ts).astimezone(ZoneInfo(TZ))
            return dt.strftime("%b %d %I:%M %p")
        except Exception:  # noqa: BLE001
            return self.ts


@dataclass
class Ledger:
    balance: float = 0.0
    tx: list[Tx] = field(default_factory=list)

    @classmethod
    def load(cls) -> "Ledger":
        try:
            with open(LEDGER_PATH) as f:
                data = json.load(f)
            return cls(balance=float(data.get("balance", 0.0)),
                       tx=[Tx(**t) for t in data.get("tx", [])])
        except (FileNotFoundError, ValueError):
            return cls()

    def save(self) -> None:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = LEDGER_PATH + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"balance": self.balance, "tx": [asdict(t) for t in self.tx]}, f, indent=2)
        os.replace(tmp, LEDGER_PATH)

    def add(self, user: str, kind: str, amount: float, note: str) -> Tx:
        self.balance += amount if kind == "deposit" else -amount
        t = Tx(ts=datetime.now(timezone.utc).isoformat(timespec="seconds"), user=user,
               kind=kind, amount=amount, note=note, balance_after=round(self.balance, 2))
        self.tx.append(t)
        self.save()
        return t

    def undo(self) -> Tx | None:
        if not self.tx:
            return None
        t = self.tx.pop()
        self.balance -= t.amount if t.kind == "deposit" else -t.amount
        self.balance = round(self.balance, 2)
        self.save()
        return t


LEDGER = Ledger.load()

AMOUNT_RE = re.compile(r"[-+]?\$?\s*([\d,]+(?:\.\d+)?)")


def parse_amount(token: str) -> float | None:
    m = AMOUNT_RE.fullmatch(token.strip())
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def parse_entry(text: str) -> tuple[str, float, str] | str | None:
    """Returns (kind, amount, note), or an error string, or None if it's not a transaction."""
    text = text.strip()
    if not text:
        return None
    first, _, rest = text.partition(" ")
    low = first.lower().lstrip("/")

    kind = None
    amount_str = None
    note = rest.strip()

    if low in DEPOSIT_WORDS:
        kind = "deposit"
    elif low in WITHDRAW_WORDS:
        kind = "withdrawal"
    elif first.startswith("+"):
        kind, amount_str, note = "deposit", first, text[1:].strip()
        # re-split: "+500 note"
        amount_str, _, note = text.lstrip("+").strip().partition(" ")
    elif first.startswith("-"):
        amount_str, _, note = text.lstrip("-").strip().partition(" ")
        kind = "withdrawal"
    else:
        return None  # not a transaction message

    if amount_str is None:
        amount_str, _, note = rest.strip().partition(" ")

    amount = parse_amount(amount_str)
    if amount is None:
        return f"I didn't catch the amount. Try: {first} 100 optional note"
    if amount <= 0:
        return "The amount must be more than 0."
    return kind, round(amount, 2), note.strip()


def _name(update: Update) -> str:
    u = update.effective_user
    return (u.full_name or u.username or str(u.id)) if u else "someone"


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Bank tracker. I keep a running balance.\n\n"
        "Add money:  deposit 500 note   (or +500 note, or /dep 500 note)\n"
        "Take money: withdraw 200 note  (or -200 note, or /wd 200 note)\n"
        "The note is optional.\n\n"
        "/balance — current balance\n"
        "/history [n] — recent transactions\n"
        "/undo — remove the last transaction\n\n"
        f"Current balance: {money(LEDGER.balance)}"
    )


async def chatid(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    user = update.effective_user
    await update.message.reply_text(
        f"Chat ID: {chat.id}\n"
        f"Your user ID: {user.id if user else 'n/a'}\n\n"
        "To let everyone in this chat use the bot, add this chat ID to "
        "ALLOWED_CHAT_IDS in Railway (comma-separated for more than one)."
    )


async def balance(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    n = len(LEDGER.tx)
    await update.message.reply_text(f"💰 Balance: {money(LEDGER.balance)}  ({n} transaction{'s' if n != 1 else ''})")


async def history(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        count = int(ctx.args[0]) if ctx.args else 10
    except (ValueError, IndexError):
        count = 10
    count = max(1, min(count, 50))
    items = LEDGER.tx[-count:]
    if not items:
        await update.message.reply_text("No transactions yet.")
        return
    lines = []
    for t in items:
        sign = "+" if t.kind == "deposit" else "-"
        note = f" — {t.note}" if t.note else ""
        lines.append(f"{sign}{money(t.amount)}{note}  ({t.when()}, {t.user}) → {money(t.balance_after)}")
    lines.append(f"\n💰 Balance: {money(LEDGER.balance)}")
    await update.message.reply_text("\n".join(lines))


async def undo(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    t = LEDGER.undo()
    if not t:
        await update.message.reply_text("Nothing to undo.")
        return
    sign = "+" if t.kind == "deposit" else "-"
    note = f" — {t.note}" if t.note else ""
    await update.message.reply_text(
        f"Undid {sign}{money(t.amount)}{note}.\n💰 Balance: {money(LEDGER.balance)}"
    )


async def record(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    # Commands (/dep, /wd) pass args; plain text comes through message.text.
    if ctx.args is not None and update.message.text.startswith("/"):
        cmd = update.message.text.split()[0].lstrip("/").lower().split("@")[0]
        kind = "deposit" if cmd in DEPOSIT_WORDS else "withdrawal"
        amount_str = ctx.args[0] if ctx.args else ""
        amount = parse_amount(amount_str)
        if amount is None or amount <= 0:
            await update.message.reply_text(f"Usage: /{cmd} 100 optional note")
            return
        note = " ".join(ctx.args[1:]).strip()
        parsed = (kind, round(amount, 2), note)
    else:
        result = parse_entry(update.message.text or "")
        if result is None:
            return  # not a transaction; ignore
        if isinstance(result, str):
            await update.message.reply_text(result)
            return
        parsed = result

    kind, amount, note = parsed
    t = LEDGER.add(_name(update), kind, amount, note)
    sign = "+" if kind == "deposit" else "-"
    note_line = f"\nNote: {note}" if note else ""
    await update.message.reply_text(
        f"{'📥 Deposit' if kind == 'deposit' else '📤 Withdrawal'}: {sign}{money(amount)}{note_line}\n"
        f"💰 Balance: {money(LEDGER.balance)}"
    )


def _ids(name: str) -> set[int]:
    return {int(x) for x in os.getenv(name, "").replace(" ", "").split(",") if x}


def main() -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN")
    user_ids, chat_ids = _ids("ALLOWED_USER_IDS"), _ids("ALLOWED_CHAT_IDS")
    if not user_ids and not chat_ids:
        raise RuntimeError("Set ALLOWED_USER_IDS and/or ALLOWED_CHAT_IDS")

    gate = filters.User(user_id=list(user_ids)) if user_ids else filters.Chat(chat_id=[])
    if chat_ids:
        gate = gate | filters.Chat(chat_id=list(chat_ids))

    app = Application.builder().token(token).build()
    # /chatid is intentionally ungated so a new chat can discover its ID before being whitelisted.
    app.add_handler(CommandHandler("chatid", chatid))
    app.add_handler(CommandHandler(["start", "help"], start, filters=gate))
    app.add_handler(CommandHandler("balance", balance, filters=gate))
    app.add_handler(CommandHandler("bal", balance, filters=gate))
    app.add_handler(CommandHandler(["history", "log"], history, filters=gate))
    app.add_handler(CommandHandler("undo", undo, filters=gate))
    app.add_handler(CommandHandler(list(DEPOSIT_WORDS | WITHDRAW_WORDS), record, filters=gate))
    app.add_handler(MessageHandler(gate & filters.TEXT & ~filters.COMMAND, record))

    async def on_error(update: object, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        log.error("error", exc_info=ctx.error)

    app.add_error_handler(on_error)
    log.info("Bank bot running. Balance %s, %d tx", money(LEDGER.balance), len(LEDGER.tx))
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
