from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton
import asyncio
import logging
import config  # Импортируем модуль config

logger = logging.getLogger('telegram_bot')

class TelegramBot:
    def __init__(self, copy_trade_manager):
        # Используем переменные из модуля config
        self.bot = Bot(token=config.TELEGRAM_BOT_TOKEN)
        self.dp = Dispatcher()
        self.copy_trade_manager = copy_trade_manager
        self.setup_handlers()

    def setup_handlers(self):
        @self.dp.message(Command("start"))
        async def cmd_start(message: Message):
            keyboard = ReplyKeyboardMarkup(
                keyboard=[
                    [KeyboardButton(text="▶️ Старт"),KeyboardButton(text="⏹️ Стоп")],
                    [KeyboardButton(text="🔄 Статус"),KeyboardButton(text="📊 Баланс")],
                    [KeyboardButton(text= "📋 Детали позиций")]
                ],
                resize_keyboard=True
            )
            await message.answer("🤖 OKX Copy Trade Bot", reply_markup=keyboard)

        @self.dp.message(F.text == "🔄 Статус")
        async def cmd_status(message: Message):
            status = "🟢 Работает" if self.copy_trade_manager.is_running else "🔴 Остановлен"
            await message.answer(f"Статус: {status}")

        @self.dp.message(F.text == "▶️ Старт")
        async def cmd_start_trading(message: Message):
            if not self.copy_trade_manager.is_running:
                self.copy_trade_manager.is_running = True
                asyncio.create_task(self.copy_trade_manager.start_copy_trading(self))
                await message.answer("✅ Запущено!")
            else:
                await message.answer("⚠️ Уже запущено")

        @self.dp.message(F.text == "⏹️ Стоп")
        async def cmd_stop_trading(message: Message):
            if self.copy_trade_manager.is_running:
                self.copy_trade_manager.stop_copy_trading()
                await message.answer("⏹️ Остановлено!")
            else:
                await message.answer("⚠️ Уже остановлено")

        @self.dp.message(F.text == "📊 Баланс")
        async def cmd_balance(message: Message):
            try:
                master_balance = await self.copy_trade_manager.master_client.get_balance()
                follower_balance = await self.copy_trade_manager.follower_client.get_balance()
                await message.answer(f"Мастер: {master_balance:.2f} USDT\nФоловер: {follower_balance:.2f} USDT")
            except Exception as e:
                await message.answer(f"❌ Ошибка: {e}")

        @self.dp.message(F.text == "📋 Детали позиций")
        async def cmd_position_details(message: Message):
            try:
                # Теперь compare_positions возвращает 3 значения
                adjustments, master_sizes, follower_sizes = await self.copy_trade_manager.compare_positions()

                response = "📊 Детали позиций:\n\n"
                response += "Мастер:\n"
                for inst_id, size in master_sizes.items():
                    side = "LONG" if size > 0 else "SHORT"
                    response += f"{inst_id}: {abs(size):.4f} ({side})\n"

                response += "\nФоловер:\n"
                for inst_id, size in follower_sizes.items():
                    side = "LONG" if size > 0 else "SHORT"
                    response += f"{inst_id}: {abs(size):.4f} ({side})\n"

                response += "\nКорректировки:\n"
                for inst_id, diff in adjustments.items():
                    action = "УВЕЛИЧИТЬ" if diff > 0 else "УМЕНЬШИТЬ"
                    response += f"{inst_id}: {action} на {abs(diff):.4f}\n"

                if not adjustments:
                    response += "Нет корректировок\n"

                await message.answer(response)

            except Exception as e:
                await message.answer(f"❌ Ошибка: {e}")

        @self.dp.message(F.text == "📈 История корректировок")
        async def cmd_adjustment_history(message: Message):
            try:
                history = self.copy_trade_manager.adjustment_history
                if not history:
                    await message.answer("История корректировок пуста")
                    return

                response = "📈 История корректировок:\n\n"
                for i, entry in enumerate(history[-5:]):  # Последние 5 записей
                    response += f"Запись {i+1}:\n"
                    for inst_id, diff in entry['adjustments'].items():
                        response += f"  {inst_id}: {diff:+.4f}\n"
                    response += "\n"

                await message.answer(response)

            except Exception as e:
                await message.answer(f"❌ Ошибка: {e}")

    async def send_log_message(self, message: str):
        try:
            await self.bot.send_message(chat_id=config.TELEGRAM_LOG_CHAT_ID, text=message)
        except Exception as e:
            logger.error(f"Log message error: {e}")

    async def send_admin_message(self, message: str):
        try:
            await self.bot.send_message(chat_id=config.TELEGRAM_ADMIN_CHAT_ID, text=message)
        except Exception as e:
            logger.error(f"Admin message error: {e}")

    async def start(self):
        try:
            logger.info("Starting Telegram bot...")
            await self.send_admin_message("🤖 Бот запущен")
            await self.dp.start_polling(self.bot)
        except Exception as e:
            logger.error(f"Bot startup error: {e}")