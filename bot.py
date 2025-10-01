# bot.py

import os
import logging
import sqlite3
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ParseMode
from telegram.ext import (
    Updater,
    CommandHandler,
    MessageHandler,
    Filters,
    CallbackContext,
    CallbackQueryHandler,
)

# Load environment variables from .env file
load_dotenv()

# --- Configuration ---
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "@YourAdminUsername") # Set a default if not in .env
AIRDROP_AMOUNT = 1000
REFERRAL_BONUS = 100
MIN_WITHDRAW_REFERRALS = 20
BOT_USERNAME = "" # Will be fetched automatically
CHANNELS_TO_JOIN = ["@channel1", "@channel2"] # Add your channel usernames here

# --- Logging ---
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# --- Database Setup ---
def init_db():
    """Initializes the SQLite database and creates the users table if it doesn't exist."""
    conn = sqlite3.connect('airdrop.db')
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            balance REAL DEFAULT 0,
            referrals INTEGER DEFAULT 0,
            referred_by INTEGER
        )
    ''')
    conn.commit()
    conn.close()

def add_user(user_id: int, username: str, referred_by: int = None):
    """Adds a new user to the database."""
    conn = sqlite3.connect('airdrop.db')
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO users (user_id, username, referred_by) VALUES (?, ?, ?)",
            (user_id, username, referred_by)
        )
        conn.commit()
    except sqlite3.IntegrityError:
        logger.warning(f"User {user_id} already exists in the database.")
    finally:
        conn.close()

def get_user(user_id: int):
    """Retrieves user data from the database."""
    conn = sqlite3.connect('airdrop.db')
    cursor = conn.cursor()
    cursor.execute("SELECT user_id, username, balance, referrals, referred_by FROM users WHERE user_id = ?", (user_id,))
    user = cursor.fetchone()
    conn.close()
    return user

def update_user_balance(user_id: int, amount: float, is_referral: bool = False):
    """Updates a user's balance and referral count if applicable."""
    conn = sqlite3.connect('airdrop.db')
    cursor = conn.cursor()
    if is_referral:
        cursor.execute("UPDATE users SET balance = balance + ?, referrals = referrals + 1 WHERE user_id = ?", (amount, user_id))
    else:
        cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id))
    conn.commit()
    conn.close()

# --- Bot Handlers ---

def start(update: Update, context: CallbackContext) -> None:
    """Handles the /start command."""
    user = update.effective_user
    user_id = user.id
    db_user = get_user(user_id)

    # Handle referral
    if context.args and len(context.args) > 0:
        referrer_id = int(context.args[0])
        if referrer_id != user_id and not db_user:
            # New user referred by someone
            add_user(user_id, user.username, referred_by=referrer_id)
            update_user_balance(referrer_id, REFERRAL_BONUS, is_referral=True)
            logger.info(f"User {user_id} was referred by {referrer_id}")
            try:
                context.bot.send_message(
                    chat_id=referrer_id,
                    text=f"🎉 Congratulations! A new user has joined using your referral link.\n\nYou've received *{REFERRAL_BONUS} $BEX*.",
                    parse_mode=ParseMode.MARKDOWN
                )
            except Exception as e:
                logger.error(f"Failed to send referral notification to {referrer_id}: {e}")

    # Add user if they don't exist
    if not db_user:
        add_user(user_id, user.username)

    welcome_message = (
        f"👋 *Hello, {user.first_name}! Welcome to the BEX Airdrop Bot.*\n\n"
        "To receive your airdrop tokens, please complete the required tasks.\n\n"
        f"Click on the *'✅ Join Airdrop'* button below to get started."
    )
    keyboard = [[InlineKeyboardButton("✅ Join Airdrop", callback_data='join_airdrop')]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    update.message.reply_text(welcome_message, reply_markup=reply_markup, parse_mode=ParseMode.MARKDOWN)

def join_airdrop_callback(update: Update, context: CallbackContext) -> None:
    """Handles the 'Join Airdrop' button click."""
    query = update.callback_query
    query.answer()
    user_id = query.from_user.id
    db_user = get_user(user_id)

    # Check if user has already received the airdrop
    if db_user and db_user[2] > 0: # db_user[2] is balance
        query.edit_message_text(
            text="You have already completed the airdrop tasks.",
            reply_markup=main_menu_keyboard()
        )
        return

    tasks_message = (
        "*Please complete the following tasks to be eligible for the airdrop:*\n\n"
        f"1. Join our Telegram Channel: {CHANNELS_TO_JOIN[0]}\n"
        f"2. Join our Telegram Group: {CHANNELS_TO_JOIN[1]}\n\n"
        "After completing the tasks, please send me your Telegram username (e.g., @yourusername)."
    )
    query.edit_message_text(text=tasks_message, parse_mode=ParseMode.MARKDOWN)
    # We now expect the user to send their username as a message
    # A MessageHandler will catch this

def handle_username(update: Update, context: CallbackContext) -> None:
    """Handles the username submission after joining channels."""
    user = update.effective_user
    username = update.message.text
    if not username.startswith('@') or len(username) < 5:
        update.message.reply_text("Invalid username. Please enter a valid Telegram username starting with '@'.")
        return

    db_user = get_user(user.id)
    # Check if balance is 0, which means they haven't received the airdrop yet
    if db_user and db_user[2] == 0:
        update_user_balance(user.id, AIRDROP_AMOUNT)
        success_message = (
            f"🎉 *Congratulations! You've received {AIRDROP_AMOUNT} $BEX.*\n\n"
            "You can now access the main menu.\n\n"
            "Invite your friends to earn more! You'll get "
            f"*{REFERRAL_BONUS} $BEX* for each valid referral."
        )
        update.message.reply_text(success_message, reply_markup=main_menu_keyboard(), parse_mode=ParseMode.MARKDOWN)
    else:
        update.message.reply_text("You have already claimed your airdrop. Please use the menu below.", reply_markup=main_menu_keyboard())

def main_menu_keyboard():
    """Returns the main menu keyboard markup."""
    keyboard = [
        [InlineKeyboardButton("💰 Balance", callback_data='balance'), InlineKeyboardButton("🔗 Referral link", callback_data='referral_link')],
        [InlineKeyboardButton("📤 Withdraw", callback_data='withdraw'), InlineKeyboardButton("👤 Support", callback_data='support')]
    ]
    return InlineKeyboardMarkup(keyboard)

def menu_callback_handler(update: Update, context: CallbackContext) -> None:
    """Handles all main menu button clicks."""
    query = update.callback_query
    query.answer()
    user_id = query.from_user.id
    db_user = get_user(user_id)

    if not db_user:
        query.edit_message_text("Something went wrong. Please type /start to begin.")
        return

    # Unpack user data
    _, username, balance, referrals, _ = db_user

    if query.data == 'balance':
        message = (
            f"💰 *Your Account Balance*\n\n"
            f"👤 User: `@{username}`\n"
            f"💵 Balance: *{balance} $BEX*\n"
            f"🧑‍🤝‍🧑 Referrals: *{referrals}*"
        )
    elif query.data == 'referral_link':
        ref_link = f"https://t.me/{BOT_USERNAME}?start={user_id}"
        message = (
            f"🔗 *Your Referral Link*\n\n"
            f"Share this link with your friends to earn *{REFERRAL_BONUS} $BEX* for each valid referral.\n\n"
            f"`{ref_link}`\n\n"
            f"You have invited *{referrals}* users so far."
        )
    elif query.data == 'withdraw':
        if referrals >= MIN_WITHDRAW_REFERRALS:
             message = "✅ Withdrawals are currently being processed. We will announce when they are open."
        else:
             message = (
                f"❌ *Withdrawal Requirement Not Met*\n\n"
                f"You need at least *{MIN_WITHDRAW_REFERRALS} referrals* to be eligible for withdrawal.\n"
                f"You currently have *{referrals} referrals*."
            )
        # For now, just show "Coming Soon" as per requirements
        message = "📤 *Withdrawal*\n\nWithdrawals will be enabled soon. Please stay tuned for announcements."

    elif query.data == 'support':
        message = (
            f"👤 *Support*\n\n"
            f"If you have any questions or need assistance, please contact our admin: {ADMIN_USERNAME}"
        )
    else:
        message = "Welcome to the main menu."

    back_button = InlineKeyboardButton("⬅ Back", callback_data='back_to_main')
    query.edit_message_text(
        text=message,
        reply_markup=InlineKeyboardMarkup([[back_button]]),
        parse_mode=ParseMode.MARKDOWN,
        disable_web_page_preview=True
    )

def back_to_main_menu(update: Update, context: CallbackContext) -> None:
    """Handles the 'Back' button, returning to the main menu."""
    query = update.callback_query
    query.answer()
    message = "Welcome to the main menu. Use the buttons below to navigate."
    query.edit_message_text(text=message, reply_markup=main_menu_keyboard())

def main():
    """Start the bot."""
    global BOT_USERNAME

    # Initialize database
    init_db()

    # Create the Updater and pass it your bot's token.
    updater = Updater(BOT_TOKEN, use_context=True)

    # Get the bot's username
    BOT_USERNAME = updater.bot.get_me().username
    logger.info(f"Bot started as @{BOT_USERNAME}")


    # Get the dispatcher to register handlers
    dispatcher = updater.dispatcher

    # Register command handlers
    dispatcher.add_handler(CommandHandler("start", start))

    # Register callback query handlers
    dispatcher.add_handler(CallbackQueryHandler(join_airdrop_callback, pattern='^join_airdrop$'))
    dispatcher.add_handler(CallbackQueryHandler(menu_callback_handler, pattern='^(balance|referral_link|withdraw|support)$'))
    dispatcher.add_handler(CallbackQueryHandler(back_to_main_menu, pattern='^back_to_main$'))

    # Register message handler for username
    # This handler must be placed after others to avoid overriding commands.
    dispatcher.add_handler(MessageHandler(Filters.text & ~Filters.command, handle_username))


    # Start the Bot
    updater.start_polling()
    logger.info("Bot is polling...")

    # Run the bot until you press Ctrl-C
    updater.idle()

if __name__ == '__main__':
    main()