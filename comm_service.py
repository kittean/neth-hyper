import asyncio
import os
import pandas as pd
import logging
from telegram import Update, Bot, ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove
from telegram.ext import (
    Application, CommandHandler, ContextTypes, MessageHandler, filters, ConversationHandler
)
from telegram.error import TimedOut, NetworkError
from screener_service import Screener
from execution_service import HyperLiquidExecutionService
from strategies import STRATEGIES # Import STRATEGIES to access descriptions
import json
from dotenv import load_dotenv
from typing import Optional, List

# --- Setup Logging ---
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

CONFIG_FILE = 'config.json'

# --- Conversation States ---
# Updated states to include percentage-based SL/TP and size
(AUTH_PASSWORD, S_CHOOSE_STRATEGY, S_CHOOSE_ASSET, S_CHOOSE_TF, S_CHOOSE_SL_TYPE, S_CHOOSE_SL_PERCENTAGE,
 S_CHOOSE_TP_TYPE, S_CHOOSE_TP_PERCENTAGE, S_CHOOSE_SIZE_TYPE, S_CHOOSE_SIZE_VALUE, S_CHOOSE_LEVERAGE) = range(11)

(C_CHOOSE_ACTION, C_GET_COIN_TO_ADD, C_GET_COIN_TO_REMOVE) = range(11, 14)
(PAUSE_STRATEGY_ID, RESUME_STRATEGY_ID, EDIT_STRATEGY_ID, EDIT_STRATEGY_PARAM, EDIT_STRATEGY_VALUE) = range(14, 19)
(PNL_REPORT_PERIOD) = range(19, 20)
(COIN_INFO_DISPLAY, EXPLAIN_STRATEGY_CHOOSE, MANUAL_TRADE_ACTION) = range(20, 23)
(VOLATILITY_MONITOR_ASSET, VOLATILITY_MONITOR_TF) = range(23, 25)
(AI_CHOOSE_TIMEFRAME,) = range(25, 26)
(ALL_MARKET_INFO_CHOOSE_CATEGORY,) = range(26, 27)
(BULK_EDIT_PARAM, BULK_EDIT_VALUE) = range(27, 29)
(SYNC_STRATEGY_SOURCE_ID, SYNC_STRATEGY_TARGET_COINS) = range(29, 31)
(QUICK_LONG_STRATEGY_ID, QUICK_SHORT_STRATEGY_ID) = range(31, 33)

# New states for auto long/short toggles (now for multiple IDs)
(AUTO_LONG_TOGGLE_IDS, AUTO_SHORT_TOGGLE_IDS) = range(33, 35)


class CommunicationService:
    def __init__(self, token: str, config: dict, allowed_chat_id: str):
        self.application = Application.builder().token(token).post_init(self._post_init_callback).build()
        self.config = config
        self.allowed_chat_id = int(allowed_chat_id)
        
        self.is_authenticated = False
        load_dotenv()
        self.bot_password = os.getenv("BOT_PASSWORD")
        self.bot_running = False
        
        self.hlbot: Optional[HyperLiquidExecutionService] = None
        self.screener: Optional[Screener] = None

        self._add_handlers()
        # Add the global error handler to catch all exceptions
        self.application.add_error_handler(self._error_handler)

    async def _error_handler(self, update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Log Errors caused by Updates and notify the user."""
        logger.error(f"Exception while handling an update: {context.error}", exc_info=context.error)
        
        # Avoid getting into a loop if the error is with sending messages itself
        if isinstance(context.error, (TimedOut, NetworkError)):
            logger.warning("Telegram API TimedOut/NetworkError. The request will be retried by the library.")
            return

        try:
            error_message = f"🤖 *Bot Error* 🤖\nAn unexpected error occurred: `{context.error}`\nPlease check the logs for details."
            await self.application.bot.send_message(
                chat_id=self.allowed_chat_id,
                text=error_message,
                parse_mode='Markdown'
            )
        except Exception as e:
            logger.error(f"Failed to send the error notification message to Telegram: {e}")

    def _get_main_keyboard(self):
        trading_button = [KeyboardButton("❌ Stop Trading")] if self.bot_running else [KeyboardButton("✅ Start Trading")]
        keyboard = [
            trading_button,
            [KeyboardButton("📈 Run Strategy"), KeyboardButton("🗑️ Remove Strategy")],
            [KeyboardButton("📊 List Strategies"), KeyboardButton("📂 Open Positions")],
            [KeyboardButton("⏸️ Pause Strategy"), KeyboardButton("▶️ Resume Strategy")],
            [KeyboardButton("🔄 Sync Strategy"),KeyboardButton("📑 Explain Strategy")],
            [KeyboardButton("🛠️ Bulk Edit Strategies"), KeyboardButton("✏️ Edit Strategy")], 
            [KeyboardButton("❌ Close All Positions")], 
            [KeyboardButton("⚡ Quick Long"), KeyboardButton("⚡ Quick Short")], 
            [KeyboardButton("✔️Enable Auto Long"), KeyboardButton("⛔Disable Auto Long")], # New buttons
            [KeyboardButton("✔️Enable Auto Short"), KeyboardButton("⛔Disable Auto Short")], # New buttons
            [KeyboardButton("🎓 Manual Trade"), KeyboardButton("⚙️ Manage Coins")],
            [KeyboardButton("💰 Balance"),KeyboardButton("📜 Trade History")],
            [KeyboardButton("📡 Coin Scan"), KeyboardButton("ℹ️ Coin Info")],
            #[KeyboardButton("⚡ Volatility Monitor"), KeyboardButton("⚡ Volatility Scan")],
            [KeyboardButton("🌐 All Market Info"), KeyboardButton("🧠 AI Suggestions")],
            [KeyboardButton("❓ Help")]
        ]
        return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

    async def _auth_check(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
        if not self.is_authenticated:
            await update.message.reply_text("🔐 Please use /start to authenticate first.")
            return False 
        if self.hlbot is None or self.screener is None:
            await update.message.reply_text("⏳ Bot services are not fully initialized. Please wait a moment or try re-authenticating with /start.")
            return False 
        return True
    
    def _add_handlers(self):
        auth_filter = filters.Chat(chat_id=self.allowed_chat_id)
        back_button_filter = filters.Regex('^Back to Main Menu$')
        cancel_handler = CommandHandler('cancel', self._cancel_conversation, filters=auth_filter)
        back_to_main_handler = MessageHandler(back_button_filter & auth_filter, self._cancel_conversation)
        
        text_and_not_back_filter = filters.TEXT & ~filters.COMMAND & ~back_button_filter

        conv_fallbacks = [cancel_handler, back_to_main_handler]

        auth_handler = ConversationHandler(
            entry_points=[CommandHandler('start', self._start_command)],
            states={AUTH_PASSWORD: [MessageHandler(filters.TEXT & ~filters.COMMAND, self._verify_password)]},
            fallbacks=[CommandHandler('start', self._start_command)]
        )

        strategy_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('^📈 Run Strategy$') & auth_filter, self._add_start)],
            states={
                S_CHOOSE_STRATEGY: [MessageHandler(text_and_not_back_filter, self._add_choose_strategy)],
                S_CHOOSE_ASSET: [MessageHandler(text_and_not_back_filter, self._add_choose_asset)],
                S_CHOOSE_TF: [MessageHandler(text_and_not_back_filter, self._add_choose_tf)],
                S_CHOOSE_SL_TYPE: [MessageHandler(text_and_not_back_filter, self._add_choose_sl_type)],
                S_CHOOSE_SL_PERCENTAGE: [MessageHandler(text_and_not_back_filter, self._add_choose_sl_percentage)],
                S_CHOOSE_TP_TYPE: [MessageHandler(text_and_not_back_filter, self._add_choose_tp_type)],
                S_CHOOSE_TP_PERCENTAGE: [MessageHandler(text_and_not_back_filter, self._add_choose_tp_percentage)],
                S_CHOOSE_SIZE_TYPE: [MessageHandler(text_and_not_back_filter, self._add_choose_size_type)],
                S_CHOOSE_SIZE_VALUE: [MessageHandler(text_and_not_back_filter, self._add_choose_size_value)],
                S_CHOOSE_LEVERAGE: [MessageHandler(text_and_not_back_filter, self._add_choose_leverage)],
            },
            fallbacks=conv_fallbacks,
        )

        coin_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('^⚙️ Manage Coins$') & auth_filter, self._manage_coins_start)],
            states={
                C_CHOOSE_ACTION: [MessageHandler(text_and_not_back_filter, self._manage_coins_action)],
                C_GET_COIN_TO_ADD: [MessageHandler(text_and_not_back_filter, self._add_coin_execute)],
                C_GET_COIN_TO_REMOVE: [MessageHandler(text_and_not_back_filter, self._remove_coin_execute)],
            },
            fallbacks=conv_fallbacks,
        )
        
        manual_trade_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('^🎓 Manual Trade$') & auth_filter, self._manual_trade_start)],
            states={
                MANUAL_TRADE_ACTION: [MessageHandler(text_and_not_back_filter, self._manual_trade_start)]
            },
            fallbacks=conv_fallbacks
        )

        # Modified pause_strategy_conv to accept multiple IDs
        pause_strategy_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('^⏸️ Pause Strategy$') & auth_filter, self._pause_strategy_start)],
            states={PAUSE_STRATEGY_ID: [MessageHandler(text_and_not_back_filter, self._pause_strategy_execute)]},
            fallbacks=conv_fallbacks,
        )

        # Modified resume_strategy_conv to accept multiple IDs
        resume_strategy_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('^▶️ Resume Strategy$') & auth_filter, self._resume_strategy_start)],
            states={RESUME_STRATEGY_ID: [MessageHandler(text_and_not_back_filter, self._resume_strategy_execute)]},
            fallbacks=conv_fallbacks,
        )

        edit_strategy_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('^✏️ Edit Strategy$') & auth_filter, self._edit_strategy_start)],
            states={
                EDIT_STRATEGY_ID: [MessageHandler(text_and_not_back_filter, self._edit_strategy_choose_param)],
                EDIT_STRATEGY_PARAM: [MessageHandler(text_and_not_back_filter, self._edit_strategy_enter_value)],
                EDIT_STRATEGY_VALUE: [MessageHandler(text_and_not_back_filter, self._edit_strategy_execute)],
            },
            fallbacks=conv_fallbacks,
        )

        pnl_report_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('^📈 PnL Report$') & auth_filter, self._pnl_report_start)],
            states={PNL_REPORT_PERIOD: [MessageHandler(text_and_not_back_filter, self._pnl_report_execute)]},
            fallbacks=conv_fallbacks,
        )

        coin_info_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('^ℹ️ Coin Info$') & auth_filter, self._coin_info_start)],
            states={COIN_INFO_DISPLAY: [back_to_main_handler]},
            fallbacks=conv_fallbacks,
        )

        explain_strategy_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('^📑 Explain Strategy$') & auth_filter, self._explain_strategy_start)],
            states={EXPLAIN_STRATEGY_CHOOSE: [MessageHandler(text_and_not_back_filter, self._explain_strategy_execute)]},
            fallbacks=conv_fallbacks,
        )

        volatility_monitor_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('^⚡ Volatility Monitor$') & auth_filter, self._volatility_monitor_start)],
            states={
                VOLATILITY_MONITOR_ASSET: [MessageHandler(text_and_not_back_filter, self._volatility_monitor_choose_tf)],
                VOLATILITY_MONITOR_TF: [MessageHandler(text_and_not_back_filter, self._volatility_monitor_execute)],
            },
            fallbacks=conv_fallbacks,
        )

        ai_suggestions_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('^🧠 AI Suggestions$') & auth_filter, self._ai_suggestions_start)],
            states={
                AI_CHOOSE_TIMEFRAME: [MessageHandler(text_and_not_back_filter, self._ai_suggestions_execute)],
            },
            fallbacks=conv_fallbacks,
        )

        all_market_info_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('^🌐 All Market Info$') & auth_filter, self._all_market_info_start)],
            states={
                ALL_MARKET_INFO_CHOOSE_CATEGORY: [MessageHandler(text_and_not_back_filter, self._all_market_info_display_category)],
            },
            fallbacks=conv_fallbacks,
        )

        # New conversation for Bulk Edit Strategies
        bulk_edit_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('^🛠️ Bulk Edit Strategies$') & auth_filter, self._bulk_edit_start)],
            states={
                BULK_EDIT_PARAM: [MessageHandler(text_and_not_back_filter, self._bulk_edit_choose_param)],
                BULK_EDIT_VALUE: [MessageHandler(text_and_not_back_filter, self._bulk_edit_enter_value)],
            },
            fallbacks=conv_fallbacks,
        )

        # New conversation for Sync Strategy (modified flow)
        sync_strategy_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('^🔄 Sync Strategy$') & auth_filter, self._sync_strategy_start)],
            states={
                SYNC_STRATEGY_SOURCE_ID: [MessageHandler(text_and_not_back_filter, self._sync_strategy_get_source_id)],
                SYNC_STRATEGY_TARGET_COINS: [MessageHandler(text_and_not_back_filter, self._sync_strategy_get_target_coins)],
            },
            fallbacks=conv_fallbacks,
        )

        # New conversation for Quick Long
        quick_long_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('^⚡ Quick Long$') & auth_filter, self._quick_long_start)],
            states={
                QUICK_LONG_STRATEGY_ID: [MessageHandler(text_and_not_back_filter, self._quick_long_execute)],
            },
            fallbacks=conv_fallbacks,
        )

        # New conversation for Quick Short
        quick_short_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('^⚡ Quick Short$') & auth_filter, self._quick_short_start)],
            states={
                QUICK_SHORT_STRATEGY_ID: [MessageHandler(text_and_not_back_filter, self._quick_short_execute)],
            },
            fallbacks=conv_fallbacks,
        )

        # New conversation for Enable Auto Long (accepts multiple IDs)
        enable_auto_long_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('✔️Enable Auto Long$') & auth_filter, self._enable_auto_long_start)],
            states={
                AUTO_LONG_TOGGLE_IDS: [MessageHandler(text_and_not_back_filter, self._enable_auto_long_execute)],
            },
            fallbacks=conv_fallbacks,
        )

        # New conversation for Disable Auto Long (accepts multiple IDs)
        disable_auto_long_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('⛔Disable Auto Long$') & auth_filter, self._disable_auto_long_start)],
            states={
                AUTO_LONG_TOGGLE_IDS: [MessageHandler(text_and_not_back_filter, self._disable_auto_long_execute)],
            },
            fallbacks=conv_fallbacks,
        )

        # New conversation for Enable Auto Short (accepts multiple IDs)
        enable_auto_short_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('✔️Enable Auto Short$') & auth_filter, self._enable_auto_short_start)],
            states={
                AUTO_SHORT_TOGGLE_IDS: [MessageHandler(text_and_not_back_filter, self._enable_auto_short_execute)],
            },
            fallbacks=conv_fallbacks,
        )

        # New conversation for Disable Auto Short (accepts multiple IDs)
        disable_auto_short_conv = ConversationHandler(
            entry_points=[MessageHandler(filters.Regex('⛔Disable Auto Short$') & auth_filter, self._disable_auto_short_start)],
            states={
                AUTO_SHORT_TOGGLE_IDS: [MessageHandler(text_and_not_back_filter, self._disable_auto_short_execute)],
            },
            fallbacks=conv_fallbacks,
        )


        self.application.add_handler(auth_handler)
        self.application.add_handler(strategy_conv)
        self.application.add_handler(coin_conv)
        self.application.add_handler(manual_trade_conv)
        self.application.add_handler(pause_strategy_conv)
        self.application.add_handler(resume_strategy_conv)
        self.application.add_handler(edit_strategy_conv)
        self.application.add_handler(pnl_report_conv)
        self.application.add_handler(coin_info_conv)
        self.application.add_handler(explain_strategy_conv)
        self.application.add_handler(volatility_monitor_conv)
        self.application.add_handler(ai_suggestions_conv)
        self.application.add_handler(all_market_info_conv)
        self.application.add_handler(bulk_edit_conv)
        self.application.add_handler(sync_strategy_conv)
        self.application.add_handler(quick_long_conv) # Add Quick Long handler
        self.application.add_handler(quick_short_conv) # Add Quick Short handler
        self.application.add_handler(enable_auto_long_conv) # Add Enable Auto Long handler
        self.application.add_handler(disable_auto_long_conv) # Add Disable Auto Long handler
        self.application.add_handler(enable_auto_short_conv) # Add Enable Auto Short handler
        self.application.add_handler(disable_auto_short_conv) # Add Disable Auto Short handler
        
        self.application.add_handler(CommandHandler('remove', self._remove_strategy_execute, filters=auth_filter))
        self.application.add_handler(CommandHandler('long', self._long_command, filters=auth_filter))
        self.application.add_handler(CommandHandler('short', self._short_command, filters=auth_filter))
        self.application.add_handler(CommandHandler('limit', self._limit_command, filters=auth_filter))
        self.application.add_handler(CommandHandler('sl', self._sl_command, filters=auth_filter))
        self.application.add_handler(CommandHandler('cancel_order', self._cancel_order_command, filters=auth_filter))
        self.application.add_handler(CommandHandler('lev', self._lev_command, filters=auth_filter))
        self.application.add_handler(CommandHandler('close', self._close_command, filters=auth_filter))
        
        message_handlers = {
            '❓ Help': self._help, '📊 List Strategies': self._list, '📂 Open Positions': self._open,
            '❌ Close All Positions': self._closeall, '🗑️ Remove Strategy': self._remove_strategy_prompt,
            '💰 Balance': self._balance, '✅ Start Trading': self._start_bot, '❌ Stop Trading': self._stop_bot,
            '📜 Trade History': self._trade_history, '📡 Coin Scan': self._market_scan,
            '⚡ Volatility Scan': self._volatility_scan,
            '📈 PnL Report': self._pnl_report_start, # PnL is now a conversation entry point
        }
        for text, func in message_handlers.items():
            self.application.add_handler(MessageHandler(filters.Regex(f'^{text}$') & auth_filter, func))
        
        self.application.add_handler(MessageHandler(~auth_filter, self._unauthorized_chat))

    async def _post_init_callback(self, application: Application):
        print("Telegram bot application initialized.")
        if not self.is_authenticated:
            try:
                await application.bot.send_message(
                    chat_id=self.allowed_chat_id,
                    text="🚀 *Bot is online!* Please type `/start` to begin authentication and access bot features.",
                    parse_mode='Markdown', reply_markup=ReplyKeyboardRemove()
                )
            except Exception as e:
                print(f"Failed to send initial welcome message: {e}")

    async def _unauthorized_chat(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text("You are not authorized to use this bot.")

    async def _start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if self.is_authenticated:
            await update.message.reply_text("✅ You are already authenticated. Services are loaded.", reply_markup=self._get_main_keyboard())
            return ConversationHandler.END
        await update.message.reply_text("🔐 Please enter the bot password:", reply_markup=ReplyKeyboardRemove())
        return AUTH_PASSWORD

    async def _verify_password(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.message.text == self.bot_password:
            self.is_authenticated = True
            try:
                self.hlbot = HyperLiquidExecutionService()
                self.screener = Screener(self.hlbot, self.config.get('strategies', []))
                print("Hyperliquid execution service and Screener loaded and synced with config.")
            except Exception as e:
                await update.message.reply_text(f"❌ Error initializing trading services: {e}. Please check your .env file and try again.", reply_markup=ReplyKeyboardRemove())
                self.is_authenticated = False
                return ConversationHandler.END
            await update.message.reply_text(
                "✅ Authentication successful! Welcome. Your strategies are currently paused. Use '✅ Start Trading' to begin.",
                reply_markup=self._get_main_keyboard()
            )
            return ConversationHandler.END
        else:
            await update.message.reply_text("❌ Incorrect password. Please try again or use /start.")
            return AUTH_PASSWORD

    async def _add_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        context.user_data['new_strategy'] = {}
        keys = [[KeyboardButton(STRATEGIES[key](pd.DataFrame()).name)] for key in STRATEGIES.keys()]
        keys.append([KeyboardButton("Back to Main Menu")])
        await update.message.reply_text("Choose a strategy type to run:", reply_markup=ReplyKeyboardMarkup(keys, one_time_keyboard=True))
        return S_CHOOSE_STRATEGY

    async def _add_choose_strategy(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        strategy_name_display = update.message.text
        strategy_key = next((key for key, sc in STRATEGIES.items() if sc(pd.DataFrame()).name == strategy_name_display), None)
        if not strategy_key:
            await update.message.reply_text("Invalid strategy. Please choose from the list.")
            return S_CHOOSE_STRATEGY
        context.user_data['new_strategy']['strategy_name'] = strategy_key
        await update.message.reply_text(
            f"Enter asset ticker(s) from the allowed list, comma-separated (e.g., ETH,SOL,ADA): `{'`, `'.join(self.config.get('allowed_coins', []))}`", 
            parse_mode='Markdown', reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True)
        )
        return S_CHOOSE_ASSET

    async def _add_choose_asset(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        
        # Handle comma-separated assets
        assets_input = update.message.text.upper()
        assets = [a.strip() for a in assets_input.split(',')]
        
        invalid_assets = [a for a in assets if a not in self.config.get('allowed_coins', [])]
        if invalid_assets:
            await update.message.reply_text(f"Invalid asset(s) found: `{'`, `'.join(invalid_assets)}`. Choose from: `{'`, `'.join(self.config.get('allowed_coins', []))}`", parse_mode='Markdown')
            return S_CHOOSE_ASSET
        
        context.user_data['new_strategy']['assets'] = assets # Store as a list
        tfs = [['1m', '5m', '15m'], ['1h', '4h', '1d'], ['Back to Main Menu']]
        await update.message.reply_text("Enter the timeframe.", reply_markup=ReplyKeyboardMarkup(tfs, one_time_keyboard=True))
        return S_CHOOSE_TF

    async def _add_choose_tf(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        context.user_data['new_strategy']['tf'] = update.message.text.lower()
        await update.message.reply_text("Enable Stop-Loss?", reply_markup=ReplyKeyboardMarkup([['Yes', 'No'], ['Back to Main Menu']], one_time_keyboard=True))
        return S_CHOOSE_SL_TYPE

    async def _add_choose_sl_type(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        choice = update.message.text.lower()
        if choice == 'yes':
            context.user_data['new_strategy']['set_sl'] = True
            await update.message.reply_text("Enter Stop-Loss percentage (e.g., 2 for 2% loss):", reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
            return S_CHOOSE_SL_PERCENTAGE
        elif choice == 'no':
            context.user_data['new_strategy']['set_sl'] = False
            context.user_data['new_strategy']['sl_percentage'] = 0.0 # Store 0 if not enabled
            await update.message.reply_text("Enable Take-Profit?", reply_markup=ReplyKeyboardMarkup([['Yes', 'No'], ['Back to Main Menu']], one_time_keyboard=True))
            return S_CHOOSE_TP_TYPE
        else:
            await update.message.reply_text("Invalid choice. Please choose 'Yes' or 'No'.")
            return S_CHOOSE_SL_TYPE

    async def _add_choose_sl_percentage(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        try:
            sl_pct = float(update.message.text)
            if sl_pct < 0: # Allow 0 to disable SL if user enters it here
                await update.message.reply_text("Stop-Loss percentage cannot be negative. Please try again.")
                return S_CHOOSE_SL_PERCENTAGE
            context.user_data['new_strategy']['sl_percentage'] = sl_pct
            await update.message.reply_text("Enable Take-Profit?", reply_markup=ReplyKeyboardMarkup([['Yes', 'No'], ['Back to Main Menu']], one_time_keyboard=True))
            return S_CHOOSE_TP_TYPE
        except ValueError:
            await update.message.reply_text("Invalid number. Please enter a valid percentage.")
            return S_CHOOSE_SL_PERCENTAGE

    async def _add_choose_tp_type(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        choice = update.message.text.lower()
        if choice == 'yes':
            context.user_data['new_strategy']['set_tp'] = True
            await update.message.reply_text("Enter Take-Profit percentage (e.g., 5 for 5% gain):", reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
            return S_CHOOSE_TP_PERCENTAGE
        elif choice == 'no':
            context.user_data['new_strategy']['set_tp'] = False
            context.user_data['new_strategy']['tp_percentage'] = 0.0 # Store 0 if not enabled
            await update.message.reply_text("How would you like to set the trade size?", reply_markup=ReplyKeyboardMarkup([['USDT Amount', 'Percentage of Balance'], ['Back to Main Menu']], one_time_keyboard=True))
            return S_CHOOSE_SIZE_TYPE
        else:
            await update.message.reply_text("Invalid choice. Please choose 'Yes' or 'No'.")
            return S_CHOOSE_TP_TYPE

    async def _add_choose_tp_percentage(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        try:
            tp_pct = float(update.message.text)
            if tp_pct < 0: # Allow 0 to disable TP if user enters it here
                await update.message.reply_text("Take-Profit percentage cannot be negative. Please try again.")
                return S_CHOOSE_TP_PERCENTAGE
            context.user_data['new_strategy']['tp_percentage'] = tp_pct
            await update.message.reply_text("How would you like to set the trade size?", reply_markup=ReplyKeyboardMarkup([['USDT Amount', 'Percentage of Balance'], ['Back to Main Menu']], one_time_keyboard=True))
            return S_CHOOSE_SIZE_TYPE
        except ValueError:
            await update.message.reply_text("Invalid number. Please enter a valid percentage.")
            return S_CHOOSE_TP_PERCENTAGE

    async def _add_choose_size_type(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        size_type_choice = update.message.text.lower().replace(' ', '_')
        if size_type_choice not in ['usdt_amount', 'percentage_of_balance']:
            await update.message.reply_text("Invalid choice. Please select 'USDT Amount' or 'Percentage of Balance'.")
            return S_CHOOSE_SIZE_TYPE
        
        context.user_data['new_strategy']['size_type'] = size_type_choice
        
        # Store the chosen size type for later use
        context.user_data['new_strategy']['size_type'] = size_type_choice
        
        # Prompt for leverage first to calculate max trade size
        await update.message.reply_text("Enter the desired leverage (e.g., 10).", reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
        return S_CHOOSE_LEVERAGE # Jump to leverage first to get it for margin calculation

    async def _add_choose_leverage(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        try:
            leverage = int(update.message.text)
            if leverage <= 0:
                await update.message.reply_text("Leverage must be a positive integer. Please try again.")
                return S_CHOOSE_LEVERAGE

            context.user_data['new_strategy']['leverage'] = leverage
            
            # Now that we have leverage, calculate and display potential margin
            current_asset_for_msg = context.user_data['new_strategy']['assets'][0] 
            max_usdt_size = self.hlbot.get_max_trade_size_usdt(current_asset_for_msg, leverage)
            total_balance = self.hlbot.get_totalAccValue()

            if total_balance is None:
                await update.message.reply_text("⚠️ Could not fetch account balance due to network issues. Please try again.", reply_markup=self._get_main_keyboard())
                return ConversationHandler.END

            max_percentage_size = (max_usdt_size / total_balance * 100) if total_balance > 0 else 0

            size_type = context.user_data['new_strategy']['size_type']
            
            if size_type == 'usdt_amount':
                await update.message.reply_text(
                    f"Your current balance is `${total_balance:,.2f}`. With `{leverage}x` leverage, "
                    f"you can open a position up to approximately `${max_usdt_size:,.2f}` in USDT.\n"
                    f"Enter trade size in USDT (e.g., 20):", 
                    parse_mode='Markdown', reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True)
                )
            else: # percentage_of_balance
                await update.message.reply_text(
                    f"Your current balance is `${total_balance:,.2f}`. With `{leverage}x` leverage, "
                    f"you can open a position up to approximately `{max_percentage_size:,.2f}%` of your balance.\n"
                    f"Enter trade size as a percentage of your balance (e.g., 5 for 5%):", 
                    parse_mode='Markdown', reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True)
                )
            return S_CHOOSE_SIZE_VALUE # Move to getting the size value now
        except ValueError:
            await update.message.reply_text("Invalid number. Please enter valid leverage.")
            return S_CHOOSE_LEVERAGE

    async def _add_choose_size_value(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        try:
            size_value = float(update.message.text)
            if size_value <= 0:
                await update.message.reply_text("Trade size must be a positive number. Please try again.")
                return S_CHOOSE_SIZE_VALUE
            context.user_data['new_strategy']['size_value'] = size_value
            
            strategy_data = context.user_data['new_strategy']
            assets_to_add = strategy_data.pop('assets') # Get the list of assets
            
            added_count = 0
            failed_assets = []

            if self.screener:
                for asset in assets_to_add:
                    # Create a copy of strategy_data for each asset
                    current_strategy_data = strategy_data.copy()
                    current_strategy_data['asset'] = asset # Set the individual asset
                    
                    # Pass all the new parameters
                    new_id = self.screener.addAsset(
                        asset=current_strategy_data['asset'],
                        tf=current_strategy_data['tf'],
                        set_sl=current_strategy_data['set_sl'],
                        sl_percentage=current_strategy_data['sl_percentage'],
                        set_tp=current_strategy_data['set_tp'],
                        tp_percentage=current_strategy_data['tp_percentage'],
                        size_type=current_strategy_data['size_type'],
                        size_value=current_strategy_data['size_value'],
                        leverage=current_strategy_data['leverage'],
                        strategy_name=current_strategy_data['strategy_name'],
                        auto_long_enabled=True, # Default to enabled for new strategies
                        auto_short_enabled=True # Default to enabled for new strategies
                    )
                    if new_id is not None:
                        added_count += 1
                        # Get the display name of the strategy
                        strategy_display_name = STRATEGIES[current_strategy_data['strategy_name']](pd.DataFrame()).name
                        
                        # Format the size display
                        size_display = f"{current_strategy_data['size_value']:.2f}{'%' if current_strategy_data['size_type'] == 'percentage_of_balance' else ' USDT'}"

                        await update.message.reply_text(
                            f"✅ Strategy `{strategy_display_name}` for `{asset}` added with ID `{new_id}`.\n"
                            f"It will use `{size_display}` at `{current_strategy_data['leverage']}x` leverage.\n"
                            f"Auto Long: `Enabled` | Auto Short: `Enabled`\n" # Display new toggles
                            f"It is currently paused. Use '▶️ Resume Strategy' to start it.", 
                            parse_mode='Markdown'
                        )
                    else:
                        failed_assets.append(asset)
                        await update.message.reply_text(f"⚠️ Strategy for `{asset}` already exists or is invalid.", parse_mode='Markdown')
            else:
                await update.message.reply_text("⚠️ Bot services not initialized. Please authenticate first.", reply_markup=self._get_main_keyboard())
            
            if added_count > 0:
                await update.message.reply_text(f"Successfully added {added_count} strateg(y/ies).", reply_markup=self._get_main_keyboard())
            elif failed_assets:
                await update.message.reply_text(f"Failed to add strategies for: {', '.join(failed_assets)}.", reply_markup=self._get_main_keyboard())
            else:
                await update.message.reply_text("No strategies were added.", reply_markup=self._get_main_keyboard())

            context.user_data.clear()
            return ConversationHandler.END
        except ValueError:
            await update.message.reply_text("Invalid number. Please enter a valid size.")
            return S_CHOOSE_SIZE_VALUE
        except Exception as e:
            await update.message.reply_text(f"An unexpected error occurred: {e}", reply_markup=self._get_main_keyboard())
            context.user_data.clear()
            return ConversationHandler.END
            
    async def _manage_coins_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        await update.message.reply_text(
            f"Allowed coins: `{'`, `'.join(self.config.get('allowed_coins', []))}`\n\nWhat would you like to do?",
            parse_mode='Markdown', reply_markup=ReplyKeyboardMarkup([['Add Coin', 'Remove Coin'], ['Back to Main Menu']], one_time_keyboard=True)
        )
        return C_CHOOSE_ACTION

    async def _manage_coins_action(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        action = update.message.text
        if action == 'Add Coin':
            await update.message.reply_text("Enter the coin ticker to add (e.g., ADA).", reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
            return C_GET_COIN_TO_ADD
        elif action == 'Remove Coin':
            await update.message.reply_text("Enter the coin ticker to remove.", reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
            return C_GET_COIN_TO_REMOVE
        await update.message.reply_text("Invalid action.", reply_markup=self._get_main_keyboard())
        return ConversationHandler.END

    async def _save_coins_to_config(self):
        try:
            with open(CONFIG_FILE, 'r+') as f:
                data = json.load(f)
                data['allowed_coins'] = self.config.get('allowed_coins', [])
                f.seek(0)
                json.dump(data, f, indent=2)
                f.truncate()
        except Exception as e:
            print(f"Error saving coins to config: {e}")

    async def _add_coin_execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        coin = update.message.text.upper()
        if coin not in self.config.get('allowed_coins', []):
            self.config['allowed_coins'].append(coin)
            await self._save_coins_to_config()
            await update.message.reply_text(f"✅ `{coin}` added to allowed list.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        else:
            await update.message.reply_text(f"⚠️ `{coin}` is already in the list.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        return ConversationHandler.END

    async def _remove_coin_execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        coin = update.message.text.upper()
        if coin in self.config.get('allowed_coins', []):
            self.config['allowed_coins'].remove(coin)
            await self._save_coins_to_config()
            await update.message.reply_text(f"🗑️ `{coin}` removed from allowed list.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        else:
            await update.message.reply_text(f"⚠️ `{coin}` is not in the list.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        return ConversationHandler.END

    async def _cancel_conversation(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        context.user_data.clear()
        await update.message.reply_text("Action cancelled.", reply_markup=self._get_main_keyboard())
        return ConversationHandler.END
        
    async def _remove_strategy_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        await update.message.reply_text("Please send `/remove <ID1>,<ID2>,...` to delete one or more strategies.")

    async def _remove_strategy_execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        try:
            if not context.args:
                await update.message.reply_text("Invalid format. Please use `/remove <ID1>,<ID2>,...`.", reply_markup=self._get_main_keyboard())
                return

            # The IDs are expected as a single comma-separated string
            id_string = context.args[0]
            ids_to_remove = [int(id.strip()) for id in id_string.split(',')]
            
            removed_ids = []
            failed_ids = []

            if self.screener:
                for asset_id in ids_to_remove:
                    if self.screener.removeAsset(asset_id):
                        removed_ids.append(asset_id)
                    else:
                        failed_ids.append(asset_id)
            
            message = ""
            if removed_ids:
                message += f"✅ Strategies with IDs `{', '.join(map(str, removed_ids))}` removed.\n"
            if failed_ids:
                message += f"⚠️ Strategies with IDs `{', '.join(map(str, failed_ids))}` not found or could not be removed."
            
            if not message:
                message = "⚠️ No valid IDs provided or services not initialized."

            await update.message.reply_text(message, parse_mode='Markdown', reply_markup=self._get_main_keyboard())

        except (IndexError, ValueError):
            await update.message.reply_text("Invalid format. Please use `/remove <ID1>,<ID2>,...` and ensure all IDs are numbers.", reply_markup=self._get_main_keyboard())

    async def _pause_strategy_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        await update.message.reply_text("Please enter the ID(s) of the strategy/strategies to pause (comma-separated, e.g., 1,2,3):", reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
        return PAUSE_STRATEGY_ID

    async def _pause_strategy_execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        try:
            id_string = update.message.text
            ids_to_pause = [int(id.strip()) for id in id_string.split(',') if id.strip()]

            if not ids_to_pause:
                await update.message.reply_text("No IDs provided. Please enter comma-separated numbers.", reply_markup=self._get_main_keyboard())
                return ConversationHandler.END

            if self.screener:
                paused_ids, failed_ids = self.screener.pause_strategies(ids_to_pause)
                message = ""
                if paused_ids:
                    message += f"✅ Strategies with IDs `{', '.join(map(str, paused_ids))}` paused successfully.\n"
                if failed_ids:
                    message += f"⚠️ Strategies with IDs `{', '.join(map(str, failed_ids))}` not found or already paused."
                if not message:
                    message = "⚠️ No valid IDs provided or services not initialized."
                await update.message.reply_text(message, parse_mode='Markdown', reply_markup=self._get_main_keyboard())
            else:
                await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        except ValueError:
            await update.message.reply_text("Invalid ID(s). Please enter comma-separated numbers.", reply_markup=self._get_main_keyboard())
        finally:
            context.user_data.clear()
        return ConversationHandler.END

    async def _resume_strategy_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        await update.message.reply_text("Please enter the ID(s) of the strategy/strategies to resume (comma-separated, e.g., 1,2,3):", reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
        return RESUME_STRATEGY_ID

    async def _resume_strategy_execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        try:
            id_string = update.message.text
            ids_to_resume = [int(id.strip()) for id in id_string.split(',') if id.strip()]

            if not ids_to_resume:
                await update.message.reply_text("No IDs provided. Please enter comma-separated numbers.", reply_markup=self._get_main_keyboard())
                return ConversationHandler.END

            if self.screener:
                resumed_ids, failed_ids = self.screener.resume_strategies(ids_to_resume)
                message = ""
                if resumed_ids:
                    message += f"✅ Strategies with IDs `{', '.join(map(str, resumed_ids))}` resumed successfully.\n"
                if failed_ids:
                    message += f"⚠️ Strategies with IDs `{', '.join(map(str, failed_ids))}` not found or already running."
                if not message:
                    message = "⚠️ No valid IDs provided or services not initialized."
                await update.message.reply_text(message, parse_mode='Markdown', reply_markup=self._get_main_keyboard())
            else:
                await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        except ValueError:
            await update.message.reply_text("Invalid ID(s). Please enter comma-separated numbers.", reply_markup=self._get_main_keyboard())
        finally:
            context.user_data.clear()
        return ConversationHandler.END

    async def _edit_strategy_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        await update.message.reply_text("Please enter the ID of the strategy to edit:", reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
        return EDIT_STRATEGY_ID

    async def _edit_strategy_choose_param(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        try:
            strategy_id = int(update.message.text)
            if not self.screener or not any(s.id == strategy_id for s in self.screener.assets):
                await update.message.reply_text(f"⚠️ Strategy ID `{strategy_id}` not found.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
                return ConversationHandler.END
            context.user_data['edit_strategy_id'] = strategy_id
            keyboard = [['Size', 'Leverage'], ['Stop-Loss %', 'Take-Profit %'], ['Auto Long', 'Auto Short'], ['Back to Main Menu']] # Added auto long/short
            await update.message.reply_text("What parameter do you want to edit?", reply_markup=ReplyKeyboardMarkup(keyboard, one_time_keyboard=True))
            return EDIT_STRATEGY_PARAM
        except ValueError:
            await update.message.reply_text("Invalid ID. Please enter a number.", reply_markup=self._get_main_keyboard())
            return ConversationHandler.END

    async def _edit_strategy_enter_value(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        
        # Map display name to internal parameter name
        display_to_internal_param = {
            'size': 'size',
            'leverage': 'leverage',
            'stop-loss %': 'stop_loss_percentage',
            'take-profit %': 'take_profit_percentage',
            'auto long': 'auto_long_enabled', # New mapping
            'auto short': 'auto_short_enabled' # New mapping
        }
        
        param_display_name = update.message.text.lower()
        param = display_to_internal_param.get(param_display_name)

        if param not in display_to_internal_param.values(): # Check if the mapped param is valid
            await update.message.reply_text("Invalid parameter. Please choose 'Size', 'Leverage', 'Stop-Loss %', 'Take-Profit %', 'Auto Long', or 'Auto Short'.", reply_markup=self._get_main_keyboard())
            return ConversationHandler.END
        
        context.user_data['edit_strategy_param'] = param
        
        if param == 'size':
            await update.message.reply_text("How would you like to set the new trade size?", reply_markup=ReplyKeyboardMarkup([['USDT Amount', 'Percentage of Balance'], ['Back to Main Menu']], one_time_keyboard=True))
        elif param in ['stop_loss_percentage', 'take_profit_percentage']:
            await update.message.reply_text(f"Enter the new {param.replace('_', ' ')} (e.g., 2 for 2%, 0 to disable):", reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
        elif param in ['auto_long_enabled', 'auto_short_enabled']: # New: Prompt for boolean
            await update.message.reply_text(f"Enable {param.replace('_', ' ')}? (Yes/No)", reply_markup=ReplyKeyboardMarkup([['Yes', 'No'], ['Back to Main Menu']], one_time_keyboard=True))
        else: # Leverage
            await update.message.reply_text(f"Enter the new value for {param}:", reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
        
        return EDIT_STRATEGY_VALUE

    async def _edit_strategy_execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        strategy_id = context.user_data.get('edit_strategy_id')
        param = context.user_data.get('edit_strategy_param')
        new_value_str = update.message.text
        
        try:
            updated = False
            if param == 'size':
                # This logic now handles the two-step input for 'size' editing
                if 'edit_strategy_size_type' not in context.user_data:
                    size_type_choice = new_value_str.lower().replace(' ', '_')
                    if size_type_choice not in ['usdt_amount', 'percentage_of_balance']:
                        await update.message.reply_text("Invalid size type. Please choose 'USDT Amount' or 'Percentage of Balance'.")
                        return EDIT_STRATEGY_VALUE
                    context.user_data['edit_strategy_size_type'] = size_type_choice
                    if size_type_choice == 'usdt_amount':
                        await update.message.reply_text("Enter the new trade size in USDT (e.g., 20):", reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
                    else:
                        await update.message.reply_text("Enter the new trade size as a percentage of your balance (e.g., 5 for 5%):", reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
                    return EDIT_STRATEGY_VALUE
                else: # This is the second input for 'size' edit: the value
                    new_size_value = float(new_value_str)
                    if new_size_value < 0:
                        await update.message.reply_text("Trade size value cannot be negative. Please enter a valid number.")
                        return EDIT_STRATEGY_VALUE
                    new_size_type = context.user_data['edit_strategy_size_type']
                    if self.screener and self.screener.edit_asset_parameters(strategy_id, new_size_type=new_size_type, new_size_value=new_size_value):
                        await update.message.reply_text(f"✅ Strategy ID `{strategy_id}`: Trade size updated to `{new_size_value}` ({new_size_type.replace('_', ' ')}).", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
                        updated = True
                    else:
                        await update.message.reply_text(f"⚠️ Failed to update trade size for Strategy ID `{strategy_id}`.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
            elif param == 'leverage':
                new_value = int(new_value_str)
                if new_value <= 0:
                    await update.message.reply_text("Leverage must be a positive integer. Please try again.")
                    return EDIT_STRATEGY_VALUE
                if self.screener and self.screener.edit_asset_parameters(strategy_id, new_leverage=new_value):
                    await update.message.reply_text(f"✅ Strategy ID `{strategy_id}`: Leverage updated to `{new_value}x`.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
                    updated = True
                else:
                    await update.message.reply_text(f"⚠️ Failed to update leverage for Strategy ID `{strategy_id}`.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
            elif param == 'stop_loss_percentage':
                new_value = float(new_value_str)
                if new_value < 0:
                    await update.message.reply_text("Stop-Loss percentage cannot be negative. Please enter a valid percentage.")
                    return EDIT_STRATEGY_VALUE
                if self.screener and self.screener.edit_asset_parameters(strategy_id, new_sl_percentage=new_value):
                    status_text = f"to `{new_value}%`" if new_value > 0 else "disabled"
                    await update.message.reply_text(f"✅ Strategy ID `{strategy_id}`: Stop-Loss updated {status_text}.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
                    updated = True
                else:
                    await update.message.reply_text(f"⚠️ Failed to update Stop-Loss for Strategy ID `{strategy_id}`.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
            elif param == 'take_profit_percentage':
                new_value = float(new_value_str)
                if new_value < 0:
                    await update.message.reply_text("Take-Profit percentage cannot be negative. Please enter a valid percentage.")
                    return EDIT_STRATEGY_VALUE
                if self.screener and self.screener.edit_asset_parameters(strategy_id, new_tp_percentage=new_value):
                    status_text = f"to `{new_value}%`" if new_value > 0 else "disabled"
                    await update.message.reply_text(f"✅ Strategy ID `{strategy_id}`: Take-Profit updated {status_text}.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
                    updated = True
                else:
                    await update.message.reply_text(f"⚠️ Failed to update Take-Profit for Strategy ID `{strategy_id}`.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
            elif param == 'auto_long_enabled': # New: Handle auto long toggle
                new_value = new_value_str.lower() == 'yes'
                if self.screener and self.screener.edit_asset_parameters(strategy_id, new_auto_long_enabled=new_value):
                    status_text = "Enabled" if new_value else "Disabled"
                    await update.message.reply_text(f"✅ Strategy ID `{strategy_id}`: Auto Long set to `{status_text}`.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
                    updated = True
                else:
                    await update.message.reply_text(f"⚠️ Failed to update Auto Long for Strategy ID `{strategy_id}`.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
            elif param == 'auto_short_enabled': # New: Handle auto short toggle
                new_value = new_value_str.lower() == 'yes'
                if self.screener and self.screener.edit_asset_parameters(strategy_id, new_auto_short_enabled=new_value):
                    status_text = "Enabled" if new_value else "Disabled"
                    await update.message.reply_text(f"✅ Strategy ID `{strategy_id}`: Auto Short set to `{status_text}`.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
                    updated = True
                else:
                    await update.message.reply_text(f"⚠️ Failed to update Auto Short for Strategy ID `{strategy_id}`.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
            
            if updated:
                context.user_data.clear()
                return ConversationHandler.END
            else:
                await update.message.reply_text("An unexpected error occurred or invalid input. Please try again.", reply_markup=self._get_main_keyboard())
                context.user_data.clear()
                return ConversationHandler.END

        except ValueError:
            await update.message.reply_text("Invalid value. Please enter a valid number or 'Yes'/'No'.", reply_markup=self._get_main_keyboard())
            # Don't clear user_data if it's a value error for 'size' and we are still expecting the value
            if not (param == 'size' and 'edit_strategy_size_type' in context.user_data):
                context.user_data.clear()
            return EDIT_STRATEGY_VALUE
        except Exception as e:
            await update.message.reply_text(f"An error occurred: {e}", reply_markup=self._get_main_keyboard())
            context.user_data.clear()
            return ConversationHandler.END


    # New Bulk Edit Strategies handlers
    async def _bulk_edit_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        keyboard = [['Size', 'Leverage'], ['Timeframe', 'Stop-Loss %', 'Take-Profit %'], ['Auto Long', 'Auto Short'], ['Back to Main Menu']] # Added auto long/short
        await update.message.reply_text("What parameter do you want to bulk edit for ALL strategies?", 
                                         reply_markup=ReplyKeyboardMarkup(keyboard, one_time_keyboard=True))
        return BULK_EDIT_PARAM

    async def _bulk_edit_choose_param(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        
        # Map display name to internal parameter name
        display_to_internal_param = {
            'size': 'size',
            'leverage': 'leverage',
            'timeframe': 'timeframe',
            'stop-loss %': 'stop_loss_percentage',
            'take-profit %': 'take_profit_percentage',
            'auto long': 'auto_long_enabled', # New mapping
            'auto short': 'auto_short_enabled' # New mapping
        }

        param_display_name = update.message.text.lower()
        param = display_to_internal_param.get(param_display_name)

        if param not in display_to_internal_param.values():
            await update.message.reply_text("Invalid parameter. Please choose from 'Size', 'Leverage', 'Timeframe', 'Stop-Loss %', 'Take-Profit %', 'Auto Long', or 'Auto Short'.", 
                                             reply_markup=self._get_main_keyboard())
            return ConversationHandler.END
        
        context.user_data['bulk_edit_param'] = param
        
        if param == 'timeframe':
            tfs = [['1m', '5m', '15m'], ['1h', '4h', '1d'], ['Back to Main Menu']]
            await update.message.reply_text(f"Enter the new timeframe for all strategies:", reply_markup=ReplyKeyboardMarkup(tfs, one_time_keyboard=True))
        elif param in ['stop_loss_percentage', 'take_profit_percentage']:
            await update.message.reply_text(f"Enter {param.replace('_', ' ')} for all strategies (e.g., 2 for 2% loss, 0 to disable):", reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], one_time_keyboard=True))
        elif param == 'size':
            await update.message.reply_text("How would you like to set the new trade size for all strategies?", reply_markup=ReplyKeyboardMarkup([['USDT Amount', 'Percentage of Balance'], ['Back to Main Menu']], one_time_keyboard=True))
        elif param in ['auto_long_enabled', 'auto_short_enabled']: # New: Prompt for boolean
            await update.message.reply_text(f"Enable {param.replace('_', ' ')} for all strategies? (Yes/No)", reply_markup=ReplyKeyboardMarkup([['Yes', 'No'], ['Back to Main Menu']], one_time_keyboard=True))
        else: # Leverage
            await update.message.reply_text(f"Enter the new value for {param} for all strategies:", 
                                             reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
        return BULK_EDIT_VALUE

    async def _bulk_edit_enter_value(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        param = context.user_data.get('bulk_edit_param')
        new_value_str = update.message.text.lower()
        
        if not self.screener:
            await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
            context.user_data.clear()
            return ConversationHandler.END

        try:
            updated_count = 0
            if param == 'size':
                if 'bulk_edit_size_type' not in context.user_data:
                    size_type_choice = new_value_str.replace(' ', '_')
                    if size_type_choice not in ['usdt_amount', 'percentage_of_balance']:
                        await update.message.reply_text("Invalid size type. Please choose 'USDT Amount' or 'Percentage of Balance'.")
                        return BULK_EDIT_VALUE
                    context.user_data['bulk_edit_size_type'] = size_type_choice
                    if size_type_choice == 'usdt_amount':
                        await update.message.reply_text("Enter the new trade size in USDT for all strategies (e.g., 20):", reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
                    else:
                        await update.message.reply_text("Enter the new trade size as a percentage of your balance for all strategies (e.g., 5 for 5%):", reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
                    return BULK_EDIT_VALUE
                else:
                    new_size_value = float(new_value_str)
                    if new_size_value < 0:
                        await update.message.reply_text("Trade size value cannot be negative. Please enter a valid number.")
                        return BULK_EDIT_VALUE
                    new_size_type = context.user_data['bulk_edit_size_type']
                    updated_count = self.screener.bulk_edit_strategies(param='size', value={'type': new_size_type, 'value': new_size_value})
            elif param == 'leverage':
                new_value = int(new_value_str)
                if new_value <= 0:
                    await update.message.reply_text("Leverage must be a positive integer. Please try again.")
                    return BULK_EDIT_VALUE
                updated_count = self.screener.bulk_edit_strategies(param, new_value)
            elif param == 'timeframe':
                new_value = new_value_str
                updated_count = self.screener.bulk_edit_strategies(param, new_value)
            elif param == 'stop_loss_percentage':
                new_value = float(new_value_str)
                if new_value < 0:
                    await update.message.reply_text("Stop-Loss percentage cannot be negative. Please enter a valid percentage.")
                    return BULK_EDIT_VALUE
                updated_count = self.screener.bulk_edit_strategies(param, new_value)
            elif param == 'take_profit_percentage':
                new_value = float(new_value_str)
                if new_value < 0:
                    await update.message.reply_text("Take-Profit percentage cannot be negative. Please enter a valid percentage.")
                    return BULK_EDIT_VALUE
                updated_count = self.screener.bulk_edit_strategies(param, new_value)
            elif param == 'auto_long_enabled': # New: Bulk edit auto long
                new_value = new_value_str.lower() == 'yes'
                updated_count = self.screener.bulk_edit_strategies(param, new_value)
            elif param == 'auto_short_enabled': # New: Bulk edit auto short
                new_value = new_value_str.lower() == 'yes'
                updated_count = self.screener.bulk_edit_strategies(param, new_value)
            
            if updated_count > 0:
                await update.message.reply_text(f"✅ Successfully updated '{param}' for {updated_count} strateg(y/ies).", 
                                                 parse_mode='Markdown', reply_markup=self._get_main_keyboard())
            else:
                await update.message.reply_text(f"⚠️ No strategies were updated for '{param}'.", 
                                                 parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        except ValueError:
            await update.message.reply_text("Invalid value entered. Please try again with a valid number or selection.", 
                                             reply_markup=self._get_main_keyboard())
            if not (param == 'size' and 'bulk_edit_size_type' in context.user_data):
                context.user_data.clear()
            return BULK_EDIT_VALUE
        finally:
            # Clear user_data only if the bulk edit process is complete
            if param != 'size' or ('bulk_edit_size_type' in context.user_data and 'new_size_value' in locals()): # Check if 'new_size_value' was successfully parsed
                context.user_data.clear()
        return ConversationHandler.END

    # New Sync Strategy handlers (modified)
    async def _sync_strategy_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        await update.message.reply_text("Please enter the ID of the SOURCE strategy (the one to copy FROM):", 
                                         reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
        return SYNC_STRATEGY_SOURCE_ID

    async def _sync_strategy_get_source_id(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        try:
            source_id = int(update.message.text)
            if not self.screener or not any(s.id == source_id for s in self.screener.assets):
                await update.message.reply_text(f"⚠️ Source strategy ID `{source_id}` not found.", 
                                                 parse_mode='Markdown', reply_markup=self._get_main_keyboard())
                return ConversationHandler.END
            
            context.user_data['sync_source_id'] = source_id
            await update.message.reply_text(
                f"Enter TARGET coin(s) (comma-separated, e.g., ETH,SOL,ADA) to apply this strategy to. "
                f"Choose from allowed coins: `{'`, `'.join(self.config.get('allowed_coins', []))}`", 
                parse_mode='Markdown', reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True)
            )
            return SYNC_STRATEGY_TARGET_COINS
        except ValueError:
            await update.message.reply_text("Invalid ID. Please enter a number.", 
                                             reply_markup=self._get_main_keyboard())
            return ConversationHandler.END

    async def _sync_strategy_get_target_coins(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        try:
            source_id = context.user_data.get('sync_source_id')
            target_coins_input = update.message.text.upper()
            target_coins = [coin.strip() for coin in target_coins_input.split(',') if coin.strip()]
            
            if not target_coins:
                await update.message.reply_text("No target coins provided. Please enter comma-separated coin tickers.", 
                                                 reply_markup=self._get_main_keyboard())
                return ConversationHandler.END

            invalid_coins = [coin for coin in target_coins if coin not in self.config.get('allowed_coins', [])]
            if invalid_coins:
                await update.message.reply_text(f"Invalid coin(s) found: `{'`, `'.join(invalid_coins)}`. Choose from: `{'`, `'.join(self.config.get('allowed_coins', []))}`", parse_mode='Markdown')
                return SYNC_STRATEGY_TARGET_COINS

            if self.screener:
                synced_count, failed_coins = self.screener.sync_strategy(source_id, target_coins)
                
                message = ""
                if synced_count > 0:
                    message += f"✅ Successfully applied strategy from ID `{source_id}` to {synced_count} coin(s).\n"
                if failed_coins:
                    message += f"⚠️ Failed to apply strategy to coin(s): `{', '.join(failed_coins)}` (e.g., already existing with same config, or other error).\n"
                if not message:
                    message = "⚠️ No strategies were synced."
                
                await update.message.reply_text(message, parse_mode='Markdown', reply_markup=self._get_main_keyboard())
            else:
                await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        except ValueError:
            await update.message.reply_text("Invalid input. Please ensure coin tickers are correctly formatted.", 
                                             reply_markup=self._get_main_keyboard())
        finally:
            context.user_data.clear()
        return ConversationHandler.END


    async def _pnl_report_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        await update.message.reply_text("Select a period for the PnL report:", reply_markup=ReplyKeyboardMarkup([['Today', 'This Week'], ['This Month', 'All Time'], ['Back to Main Menu']], one_time_keyboard=True))
        return PNL_REPORT_PERIOD

    async def _pnl_report_execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        period_text = update.message.text
        period_value = period_text.lower().replace(' ', '_')
        
        pnl_data = self.hlbot.get_overall_pnl(period_value) if self.hlbot else None
        
        if pnl_data and pnl_data.get('total_trades', 0) > 0:
            msg = f"📊 *PnL Report - {period_text}:*\n"
            msg += f"Total PnL: `${pnl_data.get('total_pnl', 0):,.2f}`\n"
            msg += f"Total Closed Trades: `{pnl_data.get('total_trades', 0)}`\n"
            msg += f"Winning Trades: `{pnl_data.get('winning_trades', 0)}`\n"
            msg += f"Losing Trades: `{pnl_data.get('losing_trades', 0)}`\n"
            msg += f"Win Rate: `{pnl_data.get('win_rate', 0):.2f}%`"
        elif pnl_data is not None:
            msg = f"ℹ️ No closed trades with PnL found for the period '{period_text}'."
        else:
            msg = "⚠️ Could not generate PnL report due to network issues. Please try again later."
            
        await update.message.reply_text(msg, parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        return ConversationHandler.END

    async def _manual_trade_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        manual_trade_help_text = (
            "You can execute manual trades using the following direct commands:\n\n"
            "📈 `/long <asset> <usdt_size> <leverage>`\n"
            "📉 `/short <asset> <usdt_size> <leverage>`\n"
            "📝 `/limit <asset> <is_buy:1/0> <amount> <price> <reduce:1/0>`\n"
            "🛑 `/sl <asset> <sl_price>`\n"
            "✖️ `/cancel_order <asset> <order_id>`\n"
            "⚙️ `/lev <asset> <leverage>`\n"
            "✖️ `/close <asset>`\n\n"
            "Example: `/long btc 100 10`"
        )
        await update.message.reply_text(
            manual_trade_help_text, parse_mode='Markdown',
            reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True)
        )
        return MANUAL_TRADE_ACTION

    async def _long_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        if not self.hlbot: return await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        try:
            _, asset, size_usdt, leverage = update.message.text.split()
            asset, size_usdt, leverage = asset.upper(), float(size_usdt), int(leverage)
            if asset not in self.config.get('allowed_coins', []):
                return await update.message.reply_text(f"Asset `{asset}` not allowed.", parse_mode='Markdown')
            self.hlbot.set_leverage(asset, leverage)
            self.hlbot.generate_order(asset, size_usdt, 'usdt_amount', True, setSl=False, sl_percentage=0.0, setTp=False, tp_percentage=0.0)
            await update.message.reply_text(f"Attempting to place LONG for `{asset}` size `${size_usdt}` leverage `{leverage}x`.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        except (ValueError, IndexError):
            await update.message.reply_text("Invalid format. Usage: `/long <asset> <usdt_size> <leverage>`", reply_markup=self._get_main_keyboard())
        except Exception as e:
            await update.message.reply_text(f"An error occurred: {e}", reply_markup=self._get_main_keyboard())

    async def _short_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        if not self.hlbot: return await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        try:
            _, asset, size_usdt, leverage = update.message.text.split()
            asset, size_usdt, leverage = asset.upper(), float(size_usdt), int(leverage)
            if asset not in self.config.get('allowed_coins', []):
                return await update.message.reply_text(f"Asset `{asset}` not allowed.", parse_mode='Markdown')
            self.hlbot.set_leverage(asset, leverage)
            self.hlbot.generate_order(asset, size_usdt, 'usdt_amount', False, setSl=False, sl_percentage=0.0, setTp=False, tp_percentage=0.0)
            await update.message.reply_text(f"Attempting to place SHORT for `{asset}` size `${size_usdt}` leverage `{leverage}x`.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        except (ValueError, IndexError):
            await update.message.reply_text("Invalid format. Usage: `/short <asset> <usdt_size> <leverage>`", reply_markup=self._get_main_keyboard())
        except Exception as e:
            await update.message.reply_text(f"An error occurred: {e}", reply_markup=self._get_main_keyboard())

    async def _limit_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        if not self.hlbot: return await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        try:
            _, asset, is_buy_str, asset_amount, price, reduce_only_str = update.message.text.split()
            asset, is_buy, amount, price, reduce = asset.upper(), bool(int(is_buy_str)), float(asset_amount), float(price), bool(int(reduce_only_str))
            if asset not in self.config.get('allowed_coins', []):
                return await update.message.reply_text(f"Asset `{asset}` not allowed.", parse_mode='Markdown')
            self.hlbot.place_limit_order(asset, is_buy, amount, price, reduce)
            await update.message.reply_text(f"Attempting to place LIMIT order for `{asset}`.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        except (ValueError, IndexError):
            await update.message.reply_text("Invalid format. Usage: `/limit <asset> <is_buy:1/0> <amount> <price> <reduce:1/0>`", reply_markup=self._get_main_keyboard())
        except Exception as e:
            await update.message.reply_text(f"An error occurred: {e}", reply_markup=self._get_main_keyboard())

    async def _sl_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        if not self.hlbot: return await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        try:
            _, asset, sl_price = update.message.text.split()
            asset, sl_price = asset.upper(), float(sl_price)
            if asset not in self.config.get('allowed_coins', []):
                return await update.message.reply_text(f"Asset `{asset}` not allowed.", parse_mode='Markdown')
            
            user_positions = self.hlbot.get_all_open_positions()
            if user_positions is None:
                return await update.message.reply_text("⚠️ Could not fetch positions due to network issues.", reply_markup=self._get_main_keyboard())

            pos = next((p['position'] for p in user_positions if p['position']['coin'] == self.hlbot.get_asset_name(asset) and float(p['position']['szi']) != 0), None)
            if pos:
                self.hlbot.set_sl(self.hlbot.get_asset_name(asset), sl_price, float(pos['szi']), pos['side'] != 'L')
                await update.message.reply_text(f"Attempting to set SL for `{asset}` at `{sl_price}`.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
            else:
                await update.message.reply_text(f"⚠️ No open position found for `{asset}`.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        except (ValueError, IndexError):
            await update.message.reply_text("Invalid format. Usage: `/sl <asset> <sl_price>`", reply_markup=self._get_main_keyboard())
        except Exception as e:
            await update.message.reply_text(f"An error occurred: {e}", reply_markup=self._get_main_keyboard())

    async def _cancel_order_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        if not self.hlbot: return await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        try:
            _, asset, order_id = update.message.text.split()
            asset, order_id = asset.upper(), int(order_id)
            if asset not in self.config.get('allowed_coins', []):
                return await update.message.reply_text(f"Asset `{asset}` not allowed.", parse_mode='Markdown')
            self.hlbot.cancel_order(asset, order_id)
            await update.message.reply_text(f"Attempting to cancel order `{order_id}` for `{asset}`.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        except (ValueError, IndexError):
            await update.message.reply_text("Invalid format. Usage: `/cancel_order <asset> <order_id>`", reply_markup=self._get_main_keyboard())
        except Exception as e:
            await update.message.reply_text(f"An error occurred: {e}", reply_markup=self._get_main_keyboard())

    async def _lev_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        if not self.hlbot: return await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        try:
            _, asset, leverage = update.message.text.split()
            asset, leverage = asset.upper(), int(leverage)
            if asset not in self.config.get('allowed_coins', []):
                return await update.message.reply_text(f"Asset `{asset}` not allowed.", parse_mode='Markdown')
            self.hlbot.set_leverage(asset, leverage)
            await update.message.reply_text(f"Attempting to set leverage for `{asset}` to `{leverage}x`.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        except (ValueError, IndexError):
            await update.message.reply_text("Invalid format. Usage: `/lev <asset> <leverage>`", reply_markup=self._get_main_keyboard())
        except Exception as e:
            await update.message.reply_text(f"An error occurred: {e}", reply_markup=self._get_main_keyboard())

    async def _close_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        if not self.hlbot: return await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        try:
            _, asset = update.message.text.split()
            asset = asset.upper()
            if asset not in self.config.get('allowed_coins', []):
                return await update.message.reply_text(f"Asset `{asset}` not allowed.", parse_mode='Markdown')
            self.hlbot.close_position(asset)
            await update.message.reply_text(f"Attempting to close position for `{asset}`.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        except (ValueError, IndexError):
            await update.message.reply_text("Invalid format. Usage: `/close <asset>`", reply_markup=self._get_main_keyboard())
        except Exception as e:
            await update.message.reply_text(f"An error occurred: {e}", reply_markup=self._get_main_keyboard())

    async def _coin_info_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        if not self.hlbot or not self.screener:
            return await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        
        msg = "ℹ️ *Coin Information:*\n" + ("-" * 30) + "\n"
        allowed_coins = self.config.get('allowed_coins', [])
        if not allowed_coins:
            msg += "No allowed coins configured."
        else:
            for coin in allowed_coins:
                price = self.hlbot.get_last_price(coin)
                msg += f"*{coin}*:\n  Current Price: `${price:,.4f}`\n" if price is not None else f"*{coin}*:\n  Current Price: `N/A`\n"
                active_strats = [s for s in self.screener.assets if s.rawAssetName == coin and not s.paused]
                if active_strats:
                    msg += "  Active Strategies:\n"
                    for s in active_strats:
                        signal = 'Buy' if s.last_signal == 1 else 'Sell' if s.last_signal == -1 else 'Hold'
                        msg += (f"    - `{s.name}` (ID: `{s.id}`) ({s.tf}): Last Signal: `{signal}`\n" # Added ID
                                f"      Auto Long: `{'Enabled' if s.auto_long_enabled else 'Disabled'}` | Auto Short: `{'Enabled' if s.auto_short_enabled else 'Disabled'}`\n") # Display new toggles
                else:
                    msg += "  No active automated strategies.\n"
                msg += ("-" * 30) + "\n"
        await update.message.reply_text(msg, parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        return ConversationHandler.END

    async def _market_scan(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        if not self.hlbot: return await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        allowed_coins = self.config.get('allowed_coins', [])
        if not allowed_coins:
            return await update.message.reply_text("No allowed coins configured for coin scan.", reply_markup=self._get_main_keyboard())
        await update.message.reply_text("📡 Gathering market data, please wait...")
        
        market_data = self.hlbot.get_market_overview(allowed_coins)
        
        msg = "📡 *Coin Scan Overview:*\n" + ("-" * 30) + "\n"

        # Top Gainers
        msg += "🏆 *Top 5 Gainers (24h):*\n"
        if market_data['top_gainers']:
            for data in market_data['top_gainers']:
                price, change = data.get('current_price'), data.get('24h_change_percent')
                msg += f"  *{data['coin']}*: `${price:,.4f}` (`{change:+.2f}%`)\n"
        else:
            msg += "  `N/A`\n"
        msg += ("-" * 30) + "\n"

        # Top Losers
        msg += "📉 *Top 5 Losers (24h):*\n"
        if market_data['top_losers']:
            for data in market_data['top_losers']:
                price, change = data.get('current_price'), data.get('24h_change_percent')
                msg += f"  *{data['coin']}*: `${price:,.4f}` (`{change:+.2f}%`)\n"
        else:
            msg += "  `N/A`\n"
        msg += ("-" * 30) + "\n"

        # High Volume
        msg += "📈 *Top 5 Volume (24h):*\n" # Changed emoji to be more consistent with 'volume'
        if market_data['high_volume']:
            for data in market_data['high_volume']:
                price, volume = data.get('current_price'), data.get('24h_volume_usdt')
                msg += f"  *{data['coin']}*: `${price:,.4f}` (Vol: `${volume:,.2f}`)\n"
        else:
            msg += "  `N/A`\n"
        msg += ("-" * 30) + "\n"
        
        for i in range(0, len(msg), 4096):
            await update.message.reply_text(msg[i:i+4096], parse_mode='Markdown', reply_markup=self._get_main_keyboard())

    async def _volatility_monitor_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        context.user_data['volatility_asset'] = None
        await update.message.reply_text(
            f"Enter asset ticker from the allowed list: `{'`, `'.join(self.config.get('allowed_coins', []))}`", 
            parse_mode='Markdown', reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True)
        )
        return VOLATILITY_MONITOR_ASSET

    async def _volatility_monitor_choose_tf(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        asset = update.message.text.upper()
        if asset not in self.config.get('allowed_coins', []):
            await update.message.reply_text(f"Asset not allowed. Choose from: `{'`, `'.join(self.config.get('allowed_coins', []))}`", parse_mode='Markdown')
            return VOLATILITY_MONITOR_ASSET
        context.user_data['volatility_asset'] = asset
        tfs = [['1m', '5m', '15m'], ['1h', '4h', '1d'], ['Back to Main Menu']]
        await update.message.reply_text("Enter the timeframe for volatility calculation (e.g., 1h, 1d).", reply_markup=ReplyKeyboardMarkup(tfs, one_time_keyboard=True))
        return VOLATILITY_MONITOR_TF

    async def _volatility_monitor_execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        asset = context.user_data.get('volatility_asset')
        timeframe = update.message.text.lower()
        
        if not self.hlbot:
            await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
            context.user_data.clear()
            return ConversationHandler.END

        await update.message.reply_text(f"Calculating volatility for `{asset}` on `{timeframe}` timeframe, please wait...", parse_mode='Markdown')
        
        atr_value = self.hlbot.get_asset_volatility(asset, timeframe)
        
        if atr_value is not None:
            msg = f"⚡ *Volatility (ATR) for {asset} ({timeframe}):*\n"
            msg += f"  ATR (14-period): `{atr_value:,.4f}`"
        else:
            msg = f"⚠️ Could not retrieve volatility for `{asset}` on `{timeframe}`. Ensure the asset and timeframe are valid."
        
        await update.message.reply_text(msg, parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        context.user_data.clear()
        return ConversationHandler.END

    async def _volatility_scan(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        if not self.hlbot: return await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        allowed_coins = self.config.get('allowed_coins', [])
        if not allowed_coins:
            return await update.message.reply_text("No allowed coins configured for volatility scan.", reply_markup=self._get_main_keyboard())
        
        await update.message.reply_text("Scanning volatility for all allowed coins (1h timeframe), please wait...")
        
        # You can make timeframe and length configurable if needed, for simplicity using defaults
        volatility_data = self.hlbot.scan_volatility(allowed_coins, timeframe='1h', length=14)
        
        msg = "⚡ *Volatility Scan (1h ATR - Top 10):*\n" + ("-" * 30) + "\n"
        if volatility_data:
            for i, data in enumerate(volatility_data[:10]): # Show top 10 most volatile
                msg += f"  {i+1}. *{data['coin']}*: `{data['atr']:,.4f}`\n"
        else:
            msg += "  `No volatility data available.`\n"
        msg += ("-" * 30) + "\n"

        for i in range(0, len(msg), 4096):
            await update.message.reply_text(msg[i:i+4096], parse_mode='Markdown', reply_markup=self._get_main_keyboard())

    async def _all_market_info_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Starts the 'All Market Info' conversation."""
        if not await self._auth_check(update, context): return ConversationHandler.END
        
        keyboard = [
            [KeyboardButton("🏆 Top Gainers"), KeyboardButton("📉 Top Losers")],
            [KeyboardButton("🔥 Top Volume")],
            [KeyboardButton("Back to Main Menu")]
        ]
        await update.message.reply_text(
            "🌐 Please select a category to view:",
            reply_markup=ReplyKeyboardMarkup(keyboard, one_time_keyboard=True, resize_keyboard=True)
        )
        return ALL_MARKET_INFO_CHOOSE_CATEGORY

    async def _all_market_info_display_category(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Displays the top 20 coins for the selected market category."""
        if not await self._auth_check(update, context): return ConversationHandler.END
        if not self.hlbot: return await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())

        choice = update.message.text
        await update.message.reply_text(f"🌐 Fetching data for {choice}, please wait...")

        all_markets_categorized = self.hlbot.get_full_market_scan()

        if not all_markets_categorized:
            await update.message.reply_text("Could not retrieve market data.", reply_markup=self._get_main_keyboard())
            return ConversationHandler.END

        category_key = ""
        header = ""
        if "Top Gainers" in choice:
            category_key = "gainers"
            header = "🏆 *Top 20 Gainers (24h)*\n\n"
        elif "Top Losers" in choice:
            category_key = "losers"
            header = "📉 *Top 20 Losers (24h)*\n\n"
        elif "Top Volume" in choice:
            category_key = "volume"
            header = "🔥 *Top 20 by Volume (24h)*\n\n"
        else:
            await update.message.reply_text("Invalid category.", reply_markup=self._get_main_keyboard())
            return ConversationHandler.END

        market_data = all_markets_categorized.get(category_key, [])
        if not market_data:
            await update.message.reply_text(f"No data available for {choice}.", reply_markup=self._get_main_keyboard())
            return ConversationHandler.END

        msg = header
        for market in market_data[:20]: # Limit to top 20
            coin = market.get('coin', 'N/A')
            price = market.get('current_price')
            change = market.get('24h_change_percent')
            volume = market.get('24h_volume_usdt')

            price_str = f"${price:,.4f}" if price is not None else "`N/A`"
            change_str = f"`{change:+.2f}%`" if change is not None else "`N/A`"
            volume_str = f"`${volume:,.0f}`" if volume is not None else "`N/A`"
            emoji = "🟢" if (change or 0) >= 0 else "🔴"

            msg += f"{emoji} *{coin}* | Price: {price_str}\n"
            msg += f"  Change: {change_str} | Vol: {volume_str}\n"
            msg += "-"*25 + "\n"

        await update.message.reply_text(msg, parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        return ConversationHandler.END

    async def _ai_suggestions_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Starts the AI suggestion conversation by asking for a timeframe."""
        if not await self._auth_check(update, context): return ConversationHandler.END
        tfs = [['15m', '1h', '4h'], ['1d', 'Back to Main Menu']]
        await update.message.reply_text(
            "🧠 Please select a timeframe for the AI analysis:",
            reply_markup=ReplyKeyboardMarkup(tfs, one_time_keyboard=True)
        )
        return AI_CHOOSE_TIMEFRAME

    async def _ai_suggestions_execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handles the 'AI Suggestions' timeframe selection and execution."""
        if not await self._auth_check(update, context): return ConversationHandler.END
        
        timeframe = update.message.text.lower()
        valid_tfs = ['15m', '1h', '4h', '1d']
        if timeframe not in valid_tfs:
            await update.message.reply_text("Invalid timeframe. Please choose from the list.", reply_markup=self._get_main_keyboard())
            return ConversationHandler.END

        if not self.hlbot: 
            await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
            return ConversationHandler.END
        
        await update.message.reply_text(f"🧠 Analyzing top 20 active markets on the `{timeframe}` timeframe, please wait...")
        
        suggestions = self.hlbot.get_ai_trade_suggestions(timeframe=timeframe)
        
        msg = f"🧠 *AI Trade Suggestions ({timeframe.upper()} Timeframe):*\n\n"
        
        # Format Long Candidates
        msg += "🟢 *Long Candidates:*\n"
        if suggestions['longs']:
            for i, item in enumerate(suggestions['longs'][:5]): # Show top 5
                confidence_level = "High" if item['confidence'] > 75 else "Medium"
                msg += f" {i+1}. *{item['coin']}*: {confidence_level} Confidence ({item['confidence']}%) - Potential for `+{item['potential']:.2f}%`\n"
        else:
            msg += " `No strong long candidates found.`\n"
        
        msg += "\n" # Spacer

        # Format Short Candidates
        msg += "🔴 *Short Candidates:*\n"
        if suggestions['shorts']:
            for i, item in enumerate(suggestions['shorts'][:5]): # Show top 5
                confidence_level = "High" if item['confidence'] > 75 else "Medium"
                msg += f" {i+1}. *{item['coin']}*: {confidence_level} Confidence ({item['confidence']}%) - Potential for `-{item['potential']:.2f}%`\n"
        else:
            msg += " `No strong short candidates found.`\n"

        await update.message.reply_text(msg, parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        return ConversationHandler.END

    async def _explain_strategy_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        strategy_buttons = [[KeyboardButton(STRATEGIES[key](pd.DataFrame()).name)] for key in STRATEGIES.keys()]
        strategy_buttons.append([KeyboardButton("Back to Main Menu")])
        await update.message.reply_text("Which strategy would you like to know more about?", reply_markup=ReplyKeyboardMarkup(strategy_buttons, one_time_keyboard=True))
        return EXPLAIN_STRATEGY_CHOOSE

    async def _explain_strategy_execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        chosen_name = update.message.text
        strategy_class = next((sc for sc in STRATEGIES.values() if sc(pd.DataFrame()).name == chosen_name), None)
        if strategy_class:
            instance = strategy_class(pd.DataFrame())
            msg = f"📚 *Strategy: {instance.name}*\n\n{instance.description}"
        else:
            msg = "⚠️ Strategy not found."
        await update.message.reply_text(msg, parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        return ConversationHandler.END

    async def _quick_long_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        await update.message.reply_text("Please enter the ID of the strategy to use for a QUICK LONG position:", 
                                         reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
        return QUICK_LONG_STRATEGY_ID

    async def _quick_long_execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        try:
            strategy_id = int(update.message.text)
            if not self.screener:
                await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
                return ConversationHandler.END

            strategy_config = self.screener.get_strategy_config_by_id(strategy_id)

            if strategy_config:
                asset = strategy_config['asset']
                size_type = strategy_config['size_type']
                size_value = strategy_config['size_value']
                leverage = strategy_config['leverage']
                set_sl = strategy_config['set_sl']
                sl_percentage = strategy_config['sl_percentage']
                set_tp = strategy_config['set_tp']
                tp_percentage = strategy_config['tp_percentage']

                # Set leverage first
                self.hlbot.set_leverage(asset, leverage)
                # Then place the order
                self.hlbot.generate_order(
                    rawAssetName=asset,
                    size_value=size_value,
                    size_type=size_type,
                    is_long=True, # This is for a LONG position
                    setSl=set_sl,
                    sl_percentage=sl_percentage,
                    setTp=set_tp,
                    tp_percentage=tp_percentage
                )
                await update.message.reply_text(
                    f"✅ Attempting to open QUICK LONG for `{asset}` using strategy ID `{strategy_id}`.\n"
                    f"Size: `{size_value}{'%' if size_type == 'percentage_of_balance' else ' USDT'}` | Leverage: `{leverage}x`",
                    parse_mode='Markdown', reply_markup=self._get_main_keyboard()
                )
            else:
                await update.message.reply_text(f"⚠️ Strategy ID `{strategy_id}` not found.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        except ValueError:
            await update.message.reply_text("Invalid ID. Please enter a number.", reply_markup=self._get_main_keyboard())
        except Exception as e:
            await update.message.reply_text(f"An error occurred while placing Quick Long order: {e}", reply_markup=self._get_main_keyboard())
        finally:
            context.user_data.clear()
        return ConversationHandler.END

    async def _quick_short_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        await update.message.reply_text("Please enter the ID of the strategy to use for a QUICK SHORT position:", 
                                         reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
        return QUICK_SHORT_STRATEGY_ID

    async def _quick_short_execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        try:
            strategy_id = int(update.message.text)
            if not self.screener:
                await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
                return ConversationHandler.END

            strategy_config = self.screener.get_strategy_config_by_id(strategy_id)

            if strategy_config:
                asset = strategy_config['asset']
                size_type = strategy_config['size_type']
                size_value = strategy_config['size_value']
                leverage = strategy_config['leverage']
                set_sl = strategy_config['set_sl']
                sl_percentage = strategy_config['sl_percentage']
                set_tp = strategy_config['set_tp']
                tp_percentage = strategy_config['tp_percentage']

                # Set leverage first
                self.hlbot.set_leverage(asset, leverage)
                # Then place the order
                self.hlbot.generate_order(
                    rawAssetName=asset,
                    size_value=size_value,
                    size_type=size_type,
                    is_long=False, # This is for a SHORT position
                    setSl=set_sl,
                    sl_percentage=sl_percentage,
                    setTp=set_tp,
                    tp_percentage=tp_percentage
                )
                await update.message.reply_text(
                    f"✅ Attempting to open QUICK SHORT for `{asset}` using strategy ID `{strategy_id}`.\n"
                    f"Size: `{size_value}{'%' if size_type == 'percentage_of_balance' else ' USDT'}` | Leverage: `{leverage}x`",
                    parse_mode='Markdown', reply_markup=self._get_main_keyboard()
                )
            else:
                await update.message.reply_text(f"⚠️ Strategy ID `{strategy_id}` not found.", parse_mode='Markdown', reply_markup=self._get_main_keyboard())
        except ValueError:
            await update.message.reply_text("Invalid ID. Please enter a number.", reply_markup=self._get_main_keyboard())
        except Exception as e:
            await update.message.reply_text(f"An error occurred while placing Quick Short order: {e}", reply_markup=self._get_main_keyboard())
        finally:
            context.user_data.clear()
        return ConversationHandler.END

    # New handlers for auto long/short toggles (now accept multiple IDs)
    async def _enable_auto_long_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        await update.message.reply_text("Please enter the ID(s) of the strategy/strategies to ENABLE Auto Long for (comma-separated, e.g., 1,2,3):", 
                                         reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
        return AUTO_LONG_TOGGLE_IDS

    async def _enable_auto_long_execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        try:
            id_string = update.message.text
            ids_to_toggle = [int(id.strip()) for id in id_string.split(',') if id.strip()]

            if not ids_to_toggle:
                await update.message.reply_text("No IDs provided. Please enter comma-separated numbers.", reply_markup=self._get_main_keyboard())
                return ConversationHandler.END

            if self.screener:
                updated_ids, failed_ids = self.screener.set_auto_long_toggles(ids_to_toggle, True)
                message = ""
                if updated_ids:
                    message += f"✅ Strategies with IDs `{', '.join(map(str, updated_ids))}`: Auto Long ENABLED.\n"
                if failed_ids:
                    message += f"⚠️ Strategies with IDs `{', '.join(map(str, failed_ids))}` not found or already enabled."
                if not message:
                    message = "⚠️ No valid IDs provided or services not initialized."
                await update.message.reply_text(message, parse_mode='Markdown', reply_markup=self._get_main_keyboard())
            else:
                await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        except ValueError:
            await update.message.reply_text("Invalid ID(s). Please enter comma-separated numbers.", reply_markup=self._get_main_keyboard())
        finally:
            context.user_data.clear()
        return ConversationHandler.END

    async def _disable_auto_long_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        await update.message.reply_text("Please enter the ID(s) of the strategy/strategies to DISABLE Auto Long for (comma-separated, e.g., 1,2,3):", 
                                         reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
        return AUTO_LONG_TOGGLE_IDS

    async def _disable_auto_long_execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        try:
            id_string = update.message.text
            ids_to_toggle = [int(id.strip()) for id in id_string.split(',') if id.strip()]

            if not ids_to_toggle:
                await update.message.reply_text("No IDs provided. Please enter comma-separated numbers.", reply_markup=self._get_main_keyboard())
                return ConversationHandler.END

            if self.screener:
                updated_ids, failed_ids = self.screener.set_auto_long_toggles(ids_to_toggle, False)
                message = ""
                if updated_ids:
                    message += f"✅ Strategies with IDs `{', '.join(map(str, updated_ids))}`: Auto Long DISABLED.\n"
                if failed_ids:
                    message += f"⚠️ Strategies with IDs `{', '.join(map(str, failed_ids))}` not found or already disabled."
                if not message:
                    message = "⚠️ No valid IDs provided or services not initialized."
                await update.message.reply_text(message, parse_mode='Markdown', reply_markup=self._get_main_keyboard())
            else:
                await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        except ValueError:
            await update.message.reply_text("Invalid ID(s). Please enter comma-separated numbers.", reply_markup=self._get_main_keyboard())
        finally:
            context.user_data.clear()
        return ConversationHandler.END

    async def _enable_auto_short_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        await update.message.reply_text("Please enter the ID(s) of the strategy/strategies to ENABLE Auto Short for (comma-separated, e.g., 1,2,3):", 
                                         reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
        return AUTO_SHORT_TOGGLE_IDS

    async def _enable_auto_short_execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        try:
            id_string = update.message.text
            ids_to_toggle = [int(id.strip()) for id in id_string.split(',') if id.strip()]

            if not ids_to_toggle:
                await update.message.reply_text("No IDs provided. Please enter comma-separated numbers.", reply_markup=self._get_main_keyboard())
                return ConversationHandler.END

            if self.screener:
                updated_ids, failed_ids = self.screener.set_auto_short_toggles(ids_to_toggle, True)
                message = ""
                if updated_ids:
                    message += f"✅ Strategies with IDs `{', '.join(map(str, updated_ids))}`: Auto Short ENABLED.\n"
                if failed_ids:
                    message += f"⚠️ Strategies with IDs `{', '.join(map(str, failed_ids))}` not found or already enabled."
                if not message:
                    message = "⚠️ No valid IDs provided or services not initialized."
                await update.message.reply_text(message, parse_mode='Markdown', reply_markup=self._get_main_keyboard())
            else:
                await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        except ValueError:
            await update.message.reply_text("Invalid ID(s). Please enter comma-separated numbers.", reply_markup=self._get_main_keyboard())
        finally:
            context.user_data.clear()
        return ConversationHandler.END

    async def _disable_auto_short_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        await update.message.reply_text("Please enter the ID(s) of the strategy/strategies to DISABLE Auto Short for (comma-separated, e.g., 1,2,3):", 
                                         reply_markup=ReplyKeyboardMarkup([['Back to Main Menu']], resize_keyboard=True, one_time_keyboard=True))
        return AUTO_SHORT_TOGGLE_IDS

    async def _disable_auto_short_execute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return ConversationHandler.END
        try:
            id_string = update.message.text
            ids_to_toggle = [int(id.strip()) for id in id_string.split(',') if id.strip()]

            if not ids_to_toggle:
                await update.message.reply_text("No IDs provided. Please enter comma-separated numbers.", reply_markup=self._get_main_keyboard())
                return ConversationHandler.END

            if self.screener:
                updated_ids, failed_ids = self.screener.set_auto_short_toggles(ids_to_toggle, False)
                message = ""
                if updated_ids:
                    message += f"✅ Strategies with IDs `{', '.join(map(str, updated_ids))}`: Auto Short DISABLED.\n"
                if failed_ids:
                    message += f"⚠️ Strategies with IDs `{', '.join(map(str, failed_ids))}` not found or already disabled."
                if not message:
                    message = "⚠️ No valid IDs provided or services not initialized."
                await update.message.reply_text(message, parse_mode='Markdown', reply_markup=self._get_main_keyboard())
            else:
                await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        except ValueError:
            await update.message.reply_text("Invalid ID(s). Please enter comma-separated numbers.", reply_markup=self._get_main_keyboard())
        finally:
            context.user_data.clear()
        return ConversationHandler.END


    async def _help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        help_text = (
            "Welcome to your Hyperliquid Trading Bot!\n\n"
            "Here are the available commands and features:\n\n"
            "📈 *Run Strategy*: Set up a new automated trading strategy.\n"
            "🗑️ *Remove Strategy*: Use `/remove <ID1>,<ID2>,...` to delete one or more strategies.\n"
            "📊 *List Strategies*: See all active strategies.\n"
            "📂 *Open Positions*: View current open positions and orders.\n"
            "⏸️ *Pause Strategy*: Pause one or more strategies by ID (e.g., `1,2,3`).\n" # Updated help
            "▶️ *Resume Strategy*: Resume one or more strategies by ID (e.g., `1,2,3`).\n" # Updated help
            "✏️ *Edit Strategy*: Change trade size (USDT amount or % of balance), leverage, Stop-Loss %, Take-Profit %, Auto Long, or Auto Short of a specific strategy.\n" # Updated help
            "🛠️ *Bulk Edit Strategies*: Change parameters (size, leverage, timeframe, SL %, TP %, Auto Long, Auto Short) for ALL strategies.\n" # Updated help
            "🔄 *Sync Strategy*: Copy configuration from one strategy to multiple target coins (creates/updates strategies).\n"
            "⚡ *Quick Long*: Open a long position using parameters from an existing strategy ID.\n"
            "⚡ *Quick Short*: Open a short position using parameters from an existing strategy ID.\n"
            "✔️Enable Auto Long: Enable automated long trades for one or more strategies (e.g., `1,2,3`).\n" # Updated help
            "⛔Disable Auto Long: Disable automated long trades for one or more strategies (e.g., `1,2,3`).\n" # Updated help
            "✔️Enable Auto Short: Enable automated short trades for one or more strategies (e.g., `1,2,3`).\n" # Updated help
            "⛔Disable Auto Short: Disable automated short trades for one or more strategies (e.g., `1,2,3`).\n" # Updated help
            "📜 *Trade History*: View your past trades.\n"
            "💰 *Balance*: Check your account value.\n"
            "📈 *PnL Report*: Get a Profit & Loss report.\n"
            "⚙️ *Manage Coins*: Add or remove coins from the allowed list.\n"
            "❌ *Close All Positions*: Close all open positions.\n"
            "✅/❌ *Start/Stop Trading*: Start or stop all automated strategies.\n"
            "🎓 Manual Trading: Use the 'Manual Trade' button for direct commands.\n"
            "ℹ️ *Coin Info*: Get price and signal info for configured coins.\n"
            "📡 *Coin Scan*: Get a market overview for allowed coins, including top movers.\n"
            "⚡ *Volatility Monitor*: Check volatility (ATR) for a specific coin and timeframe.\n"
            "⚡ *Volatility Scan*: Get a list of the most volatile allowed coins.\n"
            "🌐 *All Market Info*: Get a full overview of all Hyperliquid markets.\n"
            "🧠 *AI Suggestions*: Get AI-driven trade ideas for your allowed coins.\n"
            "📑 *Explain Strategy*: Learn about the trading strategies.\n"
            "❓ *Help*: Display this message.\n\n"
            "To cancel any action, type `/cancel` or press `Back to Main Menu`."
        )
        await update.message.reply_text(help_text, parse_mode='Markdown', reply_markup=self._get_main_keyboard())
    
    def _get_asset_list_msg(self):
        if not self.screener: return "Bot services not initialized."
        if not self.screener.assets: return "No assets in the automated strategy list."
        msg = "*Active Automated Strategies:*\n" + ("-" * 30) + "\n"
        for a in self.screener.assets:
            status = 'Paused' if a.paused else 'Running'
            signal = 'Buy' if a.last_signal == 1 else 'Sell' if a.last_signal == -1 else 'Hold'
            
            size_display = f"{a.size_value:.2f}{'%' if a.size_type == 'percentage_of_balance' else ' USDT'}"
            sl_display = f"{a.sl_percentage:.2f}%" if a.setSl else "No"
            tp_display = f"{a.tp_percentage:.2f}%" if a.setTp else "No"
            auto_long_status = "Enabled" if a.auto_long_enabled else "Disabled" # New
            auto_short_status = "Enabled" if a.auto_short_enabled else "Disabled" # New

            msg += (f"*ID:* `{a.id}` | *Asset:* `{a.coinpair}`\n"
                    f"*Strategy:* `{a.name}`\n"
                    f"*TF:* `{a.tf}` | *Leverage:* `{int(a.leverage)}x`\n"
                    f"*Size:* `{size_display}` | *SL:* `{sl_display}` | *TP:* `{tp_display}`\n"
                    f"*Auto Long:* `{auto_long_status}` | *Auto Short:* `{auto_short_status}`\n" # Display new toggles
                    f"*Last Signal:* `{signal}` | *Status:* `{status}`\n" + ("-" * 30) + "\n")
        total_acc_value = 0.0
        if self.hlbot:
            try:
                total_acc_value = self.hlbot.get_totalAccValue()
                if total_acc_value is None:
                    total_acc_value = 0.0 # Default if network fails
                total_acc_value = round(float(total_acc_value), 2)
            except Exception as e:
                print(f"Error fetching total account value: {e}")
                logger.error(f"Error fetching total account value for list display: {e}")
        msg += f"\n*Total Account Value:* `${total_acc_value:,.2f}`"
        return msg

    async def _list(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        await update.message.reply_text(self._get_asset_list_msg(), parse_mode='Markdown', reply_markup=self._get_main_keyboard())

    async def _open(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        if not self.hlbot: return await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        
        open_positions = self.hlbot.get_all_open_positions()
        open_orders = self.hlbot.get_all_open_orders()

        if open_positions is None or open_orders is None:
            await update.message.reply_text("⚠️ Could not fetch positions/orders from Hyperliquid due to network issues. Please try again later.", reply_markup=self._get_main_keyboard())
            return

        msg = "*Open Positions:*\n"
        if open_positions and any(float(p['position']['szi']) != 0 for p in open_positions):
            for p in open_positions:
                pos = p['position']
                if float(pos['szi']) != 0:
                    side = "Long" if float(pos['szi']) > 0 else "Short"
                    msg += (f"  - *{pos['coin']}* ({side})\n"
                            f"    Size: `{float(pos['szi']):.4f}` | Entry: `${float(pos['entryPx']):,.4f}`\n"
                            f"    Value: `${float(pos['positionValue']):,.2f}` | PnL: `${float(pos['unrealizedPnl']):,.2f}`\n"
                            f"    Leverage: `{pos['leverage']['value']}x` | Liq. Price: `${float(pos['liquidationPx']):,.4f}`\n" + ("-" * 20) + "\n")
        else:
            msg += "`None`\n"
        msg += "\n*Open Orders:*\n"
        if open_orders:
            for order in open_orders:
                side = "Buy" if order['isBuy'] else "Sell"
                price = f" @ `{float(order['limitPx']):,.4f}`" if 'limitPx' in order else ""
                msg += (f"  - *{order['coin']}* ({side} Limit)\n"
                        f"    Amount: `{float(order['sz']):.4f}`{price}\n"
                        f"    OID: `{order['oid']}` | Reduce Only: `{'Yes' if order['reduceOnly'] else 'No'}`\n" + ("-" * 20) + "\n")
        else:
            msg += "`None`\n"
        for i in range(0, len(msg), 4096):
            await update.message.reply_text(msg[i:i+4096], parse_mode='Markdown', reply_markup=self._get_main_keyboard())

    async def _trade_history(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        if not self.hlbot: return await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        
        history = self.hlbot.get_trade_history(limit=15)

        if history is None:
            return await update.message.reply_text("⚠️ Could not fetch trade history due to network issues. Please try again later.", reply_markup=self._get_main_keyboard())
        
        if not history:
            return await update.message.reply_text("📜 No trade history available from Hyperliquid API.", reply_markup=self._get_main_keyboard())
        
        msg = "📜 *Recent Trade Fills:*\n" + ("-" * 30) + "\n"
        for fill in history:
            pnl = fill['pnl_realized']
            
            pnl_text = ""
            if pnl != 0:
                emoji = "✅" if pnl >= 0 else "❌"
                pnl_text = f"PnL: {emoji} `${pnl:,.2f}`"
            else:
                pnl_text = "PnL: `$0.00`"

            direction_emoji = "🟢" if fill['direction'] == 'Buy' else "🔴"
            
            msg += (f"*{fill['asset']}* | {direction_emoji} {fill['direction']} | *{fill['type']}*\n"
                    f"Size: `{fill['size_asset']:.4f}` @ `${fill['price']:,.4f}`\n"
                    f"Value: `${fill['size_usdt']:,.2f}` | Fee: `${fill['fee']:,.4f}`\n"
                    f"Time: `{fill['timestamp']}`\n")
            
            msg += f"{pnl_text}\n"
            
            msg += ("-" * 30) + "\n"

        for i in range(0, len(msg), 4096):
            await update.message.reply_text(msg[i:i+4096], parse_mode='Markdown', reply_markup=self._get_main_keyboard())

    async def _closeall(self, update: Update, context: ContextTypes.DEFAULT_TYPE): 
        if not await self._auth_check(update, context): return
        if self.hlbot:
            await update.message.reply_text("✅ Closing all positions...", reply_markup=self._get_main_keyboard())
            self.hlbot.close_all_positions()
        else:
            await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
    
    async def _balance(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        if not self.hlbot: return await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())
        
        total_acc_value = self.hlbot.get_totalAccValue()
        
        if total_acc_value is None:
            msg = "⚠️ Could not fetch account balance due to network issues. Please try again later."
        else:
            msg = f"💰 *Total Account Value:* `${float(total_acc_value):,.2f}`"
            
        await update.message.reply_text(msg, parse_mode='Markdown', reply_markup=self._get_main_keyboard())

    async def _start_bot(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        if self.screener:
            self.screener.resume_all_strategies()
            self.bot_running = True
            await update.message.reply_text("✅ All trading strategies have been started.", reply_markup=self._get_main_keyboard())
        else:
            await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())

    async def _stop_bot(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._auth_check(update, context): return
        if self.screener:
            self.screener.pause_all_strategies()
            self.bot_running = False
            await update.message.reply_text("❌ All trading strategies have been stopped.", reply_markup=self._get_main_keyboard())
        else:
            await update.message.reply_text("Bot services not initialized.", reply_markup=self._get_main_keyboard())

    async def send_message(self, text: str):
        try:
            await self.application.bot.send_message(chat_id=self.allowed_chat_id, text=text, parse_mode='Markdown')
        except Exception as e:
            print(f"Failed to send startup message: {e}")

    def run(self):
        print("Telegram bot is starting polling...")
        self.application.run_polling()
