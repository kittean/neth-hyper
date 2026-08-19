import asyncio
import os
import json
from dotenv import load_dotenv
from comm_service import CommunicationService
# Removed direct imports for HyperLiquidExecutionService and Screener
# from execution_service import HyperLiquidExecutionService
# from screener_service import Screener

CONFIG_FILE = 'config.json'

def load_config():
    """Loads the configuration from config.json, creating it if it doesn't exist."""
    if not os.path.exists(CONFIG_FILE):
        print("Config file not found, creating a default one.")
        default_config = {
            "allowed_coins": ["BTC", "ETH", "SOL"],
            "strategies": []
        }
        with open(CONFIG_FILE, 'w') as f:
            json.dump(default_config, f, indent=2)
        return default_config
    
    try:
        with open(CONFIG_FILE, 'r') as f:
            return json.load(f)
    except (json.JSONDecodeError, FileNotFoundError):
        print("Error reading config file. Please check its format.")
        # Return a safe default
        return {"allowed_coins": [], "strategies": []}

def main():
    """
    Main function to initialize and run the trading bot.
    """
    print("Starting trading bot...")
    load_dotenv()
    
    config = load_config()

    telegram_bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
    telegram_chat_id = os.getenv("TELEGRAM_CHAT_ID")
    bot_password = os.getenv("BOT_PASSWORD")

    if not telegram_bot_token or not telegram_chat_id:
        print("Error: TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set in your .env file.")
        return
        
    if not bot_password:
        print("Error: BOT_PASSWORD is not set in your .env file. This is required for authentication.")
        return

    try:
        # Initialize CommunicationService with config, execution_service and screener will be initialized later
        comm_service = CommunicationService(
            token=telegram_bot_token,
            config=config, # Pass the entire config
            allowed_chat_id=telegram_chat_id
        )
        
        # The startup message is now sent after successful authentication in Telegram
        # So we no longer send it here.

        comm_service.run()

    except Exception as e:
        print(f"An error occurred during bot initialization: {e}")

if __name__ == "__main__":
    main()

