import asyncio
import logging

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[logging.FileHandler('bot.log'), logging.StreamHandler()]
)

logger = logging.getLogger('main')

async def main():
    try:
        logger.info("Step 1: Importing config...")
        import config
        logger.info("Config imported successfully")
        
        logger.info("Step 2: Importing okx_client...")
        from okx_client import CopyTradeManager
        logger.info("OKX client imported successfully")
        
        logger.info("Step 3: Importing telegram_bot...")
        from telegram_bot import TelegramBot
        logger.info("Telegram bot imported successfully")
        
        logger.info("Step 4: Initializing copy trade manager...")
        copy_manager = CopyTradeManager()
        logger.info("Copy trade manager initialized")
        
        logger.info("Step 5: Initializing telegram bot...")
        telegram_bot = TelegramBot(copy_manager)
        logger.info("Telegram bot initialized")
        
        logger.info("Step 6: Starting bot...")
        await telegram_bot.start()
        
    except Exception as e:
        logger.error(f"Main error: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())