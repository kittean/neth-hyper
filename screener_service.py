from typing import Optional, List, Type, Dict, Any, Tuple
import pandas as pd
import pandas_ta as ta
import ccxt
from execution_service import HyperLiquidExecutionService
from strategies import BaseStrategy, STRATEGIES
import os
import threading
import time
import json
from dotenv import load_dotenv

lock = threading.Lock()
CONFIG_FILE = 'config.json'

class Asset:
    def __init__(self, id: int, rawAssetName: str, tf: str, hyperliquidBot: HyperLiquidExecutionService, strategy_class: Type[BaseStrategy],
                 setSl: bool, sl_percentage: float, setTp: bool, tp_percentage: float, size_type: str, size_value: float,
                 auto_long_enabled: bool = True, auto_short_enabled: bool = True): # Added new parameters
        self.id = id
        self.coinpair = rawAssetName.upper() + "USDT"
        self.rawAssetName = rawAssetName.upper()
        self.tf = tf
        self.setSl = setSl # Boolean to enable/disable SL
        self.sl_percentage = sl_percentage # Percentage for SL
        self.setTp = setTp # Boolean to enable/disable TP
        self.tp_percentage = tp_percentage # Percentage for TP
        self.size_type = size_type # 'usdt_amount' or 'percentage_of_balance'
        self.size_value = size_value # The value (e.g., 20 for USDT, 5 for percentage)
        self.history = None
        self.last_signal = 0 
        self.leverage = 10
        self.exist = True
        self.hyperLiquidBot = hyperliquidBot
        self.strategy_class = strategy_class
        self.strategy_instance: Optional[BaseStrategy] = None
        self.paused = True
        self.auto_long_enabled = auto_long_enabled # New: Toggle for auto long
        self.auto_short_enabled = auto_short_enabled # New: Toggle for auto short

        load_dotenv()
        exchange_name = os.getenv("EXCHANGE", "bybit").lower()
        
        if hasattr(ccxt, exchange_name):
            self.exchange = getattr(ccxt, exchange_name)()
        else:
            print(f"Invalid exchange '{exchange_name}' in .env file. Defaulting to bybit.")
            self.exchange = ccxt.bybit()

        print(f"Asset {self.coinpair} with strategy '{self.name}' loaded.")

    @property
    def name(self) -> str:
        if self.strategy_instance:
            return self.strategy_instance.name
        # Create a dummy instance to get the name if strategy_instance is not yet set
        return self.strategy_class(pd.DataFrame()).name
    
    def to_dict(self) -> Dict[str, Any]:
        """Serializes the asset's configuration to a dictionary for JSON storage."""
        return {
            "asset": self.rawAssetName,
            "tf": self.tf,
            "set_sl": self.setSl,
            "sl_percentage": self.sl_percentage,
            "set_tp": self.setTp,
            "tp_percentage": self.tp_percentage,
            "size_type": self.size_type,
            "size_value": self.size_value,
            "leverage": self.leverage,
            "strategy_name": next(key for key, value in STRATEGIES.items() if value == self.strategy_class),
            "auto_long_enabled": self.auto_long_enabled, # New: Include in serialization
            "auto_short_enabled": self.auto_short_enabled # New: Include in serialization
        }

    def set_sl(self, enabled: bool, percentage: float = 0.0):
        self.setSl = enabled
        self.sl_percentage = percentage

    def set_tp(self, enabled: bool, percentage: float = 0.0):
        self.setTp = enabled
        self.tp_percentage = percentage

    def change_txn_parameters(self, size_type: str, size_value: float):
        self.size_type = size_type
        self.size_value = size_value

    def change_timeframe(self, new_tf: str):
        """Changes the timeframe of the strategy."""
        self.tf = new_tf
        # Re-fetch historical data and re-initialize strategy instance with new TF
        self.get_historical_data() 

    def get_historical_data(self):
        """
        Fetches historical OHLCV data for the asset.
        Retries up to 3 times if fetching fails.
        """
        for _ in range(3):
            try:
                data = self.exchange.fetch_ohlcv(self.coinpair, self.tf, limit=300)
                header = ['Timestamp', 'Open', 'High', 'Low', 'Close', 'Volume']
                df = pd.DataFrame(data, columns=header)
                df['Timestamp'] = pd.to_datetime(df['Timestamp'], unit='ms')
                self.history = df
                self.strategy_instance = self.strategy_class(self.history)
                time_delta = pd.to_timedelta(self.tf)
                self.nextUpdate = df["Timestamp"].iloc[-1] + time_delta
                return
            except Exception as e:
                print(f"Error fetching data for {self.coinpair}: {e}. Retrying...")
                time.sleep(5)
        # Notify if historical data fetching fails after retries
        self.hyperLiquidBot._send_telegram_notification(f"🚨 *Critical Error* 🚨\nCould not fetch historical data for `{self.coinpair}` (ID: `{self.id}`) after multiple retries. This strategy will be stopped.")
        self.exist = False # Stop the asset's thread if data cannot be fetched

    def get_slPrice(self):
        """Calculates potential stop-loss prices based on recent highs/lows."""
        limit = 50 if self.tf != '1d' else 20
        history = self.exchange.fetch_ohlcv(self.coinpair, timeframe=self.tf, limit=limit)
        return min([x[3] for x in history]), max([x[2] for x in history])

    def generateSignal(self):
        """
        Generates trading signals using the assigned strategy and executes trades.
        Sends notifications for buy/sell signals.
        """
        if self.strategy_instance is None:
            # Attempt to re-initialize strategy instance if it's None
            self.get_historical_data()
            if self.strategy_instance is None: # If still None, cannot generate signals
                return

        signals = self.strategy_instance.generate_signals()
        new_signal = signals.iloc[-1]

        # Only act if there's a new signal and it's not a 'hold' signal
        if new_signal == self.last_signal or new_signal == 0:
            return
        
        self.last_signal = new_signal
        
        # Calculate actual trade amount and SL/TP prices
        # The generate_order function in HyperLiquidExecutionService will handle the calculation
        # of actual USDT amount from percentage and SL/TP prices from percentages.

        if new_signal == 1: # Buy signal (Long)
            self.hyperLiquidBot._send_telegram_notification(
                f"📈 *Buy Signal* on `{self.coinpair}` ({self.tf}) via `{self.name}` (ID: `{self.id}`)\n"
                f"Auto Long: {'Enabled' if self.auto_long_enabled else 'Disabled'}"
            )
            if self.auto_long_enabled: # Check if auto long is enabled
                with lock:
                    self.hyperLiquidBot.close_position(self.rawAssetName) # Close any existing position first
                    time.sleep(1) # Give a moment for the close order to process
                    self.hyperLiquidBot.generate_order(
                        rawAssetName=self.rawAssetName, 
                        size_value=self.size_value, 
                        size_type=self.size_type, 
                        is_long=True, 
                        setSl=self.setSl, 
                        sl_percentage=self.sl_percentage, 
                        setTp=self.setTp, 
                        tp_percentage=self.tp_percentage
                    )
            else:
                self.hyperLiquidBot._send_telegram_notification(
                    f"ℹ️ Auto Long is DISABLED for `{self.coinpair}` (ID: `{self.id}`). Trade not executed."
                )
        elif new_signal == -1: # Sell signal (Short)
            self.hyperLiquidBot._send_telegram_notification(
                f"📉 *Sell Signal* on `{self.coinpair}` ({self.tf}) via `{self.name}` (ID: `{self.id}`)\n"
                f"Auto Short: {'Enabled' if self.auto_short_enabled else 'Disabled'}"
            )
            if self.auto_short_enabled: # Check if auto short is enabled
                with lock:
                    self.hyperLiquidBot.close_position(self.rawAssetName) # Close any existing position first
                    time.sleep(1) # Give a moment for the close order to process
                    self.hyperLiquidBot.generate_order(
                        rawAssetName=self.rawAssetName, 
                        size_value=self.size_value, 
                        size_type=self.size_type, 
                        is_long=False, 
                        setSl=self.setSl, 
                        sl_percentage=self.sl_percentage, 
                        setTp=self.setTp, 
                        tp_percentage=self.tp_percentage
                    )
            else:
                self.hyperLiquidBot._send_telegram_notification(
                    f"ℹ️ Auto Short is DISABLED for `{self.coinpair}` (ID: `{self.id}`). Trade not executed."
                )

    def run(self):
        """
        Main loop for the asset's strategy. Fetches data, generates signals, and handles pausing.
        """
        self.get_historical_data()
        if not self.exist: # If data fetching failed, stop the thread
            return

        # Initial signal generation if not paused
        if not self.paused:
            self.generateSignal()
            
        while self.exist:
            if not self.paused:
                now_utc = pd.Timestamp.utcnow().replace(tzinfo=None)
                if now_utc >= self.nextUpdate:
                    self.get_historical_data()
                    if not self.exist: # Check again if data fetching failed
                        break
                    self.generateSignal()
                
                time_to_sleep = (self.nextUpdate - pd.Timestamp.utcnow().replace(tzinfo=None)).total_seconds()
                if time_to_sleep > 0:
                    time.sleep(max(1, min(time_to_sleep, 60))) # Sleep for up to 60 seconds or until next update
                else:
                    time.sleep(1) # If somehow past nextUpdate, sleep briefly to avoid busy-wait
            else:
                # If paused, sleep for a longer duration to avoid a busy-wait loop
                time.sleep(10) # Sleep for 10 seconds when paused

class Screener:
    def __init__(self, hyperliquid_bot: HyperLiquidExecutionService, initial_strategies: List[Dict[str, Any]] = []):
        self.assets: List[Asset] = []
        self.id_count = 0
        self.hyperliquidBot = hyperliquid_bot
        self._load_initial_strategies(initial_strategies)
        print("Screener loaded and synced with config.")

    def _load_initial_strategies(self, strategies: List[Dict[str, Any]]):
        """Loads strategies from the initial configuration."""
        for config in strategies:
            # Pass save_to_config=False to avoid saving during initial load
            self.addAsset(
                asset=config['asset'],
                tf=config['tf'],
                set_sl=config.get('set_sl', False), # Default to False for older configs
                sl_percentage=config.get('sl_percentage', 0.0), # Default to 0.0
                set_tp=config.get('set_tp', False), # Default to False
                tp_percentage=config.get('tp_percentage', 0.0), # Default to 0.0
                size_type=config.get('size_type', 'usdt_amount'), # Default to 'usdt_amount'
                size_value=config.get('size_value', config.get('size', 20)), # Use 'size_value' or fallback to old 'size'
                leverage=config['leverage'],
                strategy_name=config['strategy_name'],
                auto_long_enabled=config.get('auto_long_enabled', True), # New: Load auto long setting
                auto_short_enabled=config.get('auto_short_enabled', True), # New: Load auto short setting
                save_to_config=False
            )

    def _save_strategies_to_config(self):
        """Saves the current list of strategies to the config file."""
        with lock:
            try:
                with open(CONFIG_FILE, 'r+') as f:
                    data = json.load(f)
                    data['strategies'] = [asset.to_dict() for asset in self.assets]
                    f.seek(0) # Rewind to the beginning of the file
                    json.dump(data, f, indent=2)
                    f.truncate() # Remove remaining part if new content is shorter
            except (FileNotFoundError, json.JSONDecodeError) as e:
                print(f"Error saving strategies to config: {e}")

    def addAsset(self, asset: str, tf: str, set_sl: bool, sl_percentage: float, set_tp: bool, tp_percentage: float, size_type: str, size_value: float, leverage: int, strategy_name: str, auto_long_enabled: bool = True, auto_short_enabled: bool = True, save_to_config: bool = True):
        """
        Adds a new trading strategy (Asset) to the screener.
        Returns the ID of the added asset or None if it already exists/invalid strategy.
        """
        strategy_class = STRATEGIES.get(strategy_name.lower())
        if not strategy_class:
            print(f"Strategy '{strategy_name}' not found.")
            return None
        
        # Check for existing strategy with same asset, timeframe, and strategy type
        for existing_asset in self.assets:
            if (existing_asset.rawAssetName == asset.upper() and 
                existing_asset.tf == tf and
                existing_asset.strategy_class == strategy_class):
                print(f"Strategy for {asset.upper()} on {tf} with {strategy_name} already exists.")
                return None
        
        a = Asset(self.id_count, asset, tf, self.hyperliquidBot, strategy_class,
                  set_sl, sl_percentage, set_tp, tp_percentage, size_type, size_value,
                  auto_long_enabled, auto_short_enabled) # Pass new parameters
        
        with lock: # Ensure thread-safe leverage setting
            self.hyperliquidBot.set_leverage(a.rawAssetName, leverage)
        a.leverage = leverage
        
        # Ensure new assets are added in a paused state
        a.paused = True
        
        t = threading.Thread(target=a.run, daemon=True)
        t.start()
        self.assets.append(a)
        self.id_count += 1
        if save_to_config:
            self._save_strategies_to_config()
        return a.id

    def removeAsset(self, asset_id: int) -> bool:
        """
        Removes a trading strategy by its ID.
        Sets the 'exist' flag to False to stop the asset's thread.
        """
        for a in self.assets:
            if a.id == asset_id:
                a.exist = False # Signal the thread to stop
                self.assets.remove(a)
                self._save_strategies_to_config()
                print(f"Removed asset {a.coinpair} (ID: {asset_id})")
                return True
        return False

    def _pause_strategy_single(self, asset_id: int) -> bool:
        """Internal method to pause a single specific trading strategy by its ID."""
        for asset in self.assets:
            if asset.id == asset_id:
                asset.paused = True
                print(f"Strategy ID {asset_id} ({asset.coinpair}) has been paused.")
                return True
        return False

    def pause_strategies(self, asset_ids: List[int]) -> Tuple[List[int], List[int]]:
        """Pauses multiple trading strategies by their IDs."""
        paused_ids = []
        failed_ids = []
        for asset_id in asset_ids:
            if self._pause_strategy_single(asset_id):
                paused_ids.append(asset_id)
            else:
                failed_ids.append(asset_id)
        if paused_ids:
            self._save_strategies_to_config()
        return paused_ids, failed_ids

    def _resume_strategy_single(self, asset_id: int) -> bool:
        """Internal method to resume a single specific trading strategy by its ID."""
        for asset in self.assets:
            if asset.id == asset_id:
                asset.paused = False
                print(f"Strategy ID {asset_id} ({asset.coinpair}) has been resumed.")
                return True
        return False

    def resume_strategies(self, asset_ids: List[int]) -> Tuple[List[int], List[int]]:
        """Resumes multiple trading strategies by their IDs."""
        resumed_ids = []
        failed_ids = []
        for asset_id in asset_ids:
            if self._resume_strategy_single(asset_id):
                resumed_ids.append(asset_id)
            else:
                failed_ids.append(asset_id)
        if resumed_ids:
            self._save_strategies_to_config()
        return resumed_ids, failed_ids

    def edit_asset_parameters(self, asset_id: int, new_size_type: Optional[str] = None, new_size_value: Optional[float] = None, 
                              new_leverage: Optional[int] = None, new_sl_percentage: Optional[float] = None, 
                              new_tp_percentage: Optional[float] = None,
                              new_auto_long_enabled: Optional[bool] = None, # New: Parameter for auto long toggle
                              new_auto_short_enabled: Optional[bool] = None) -> bool: # New: Parameter for auto short toggle
        """
        Edits parameters of an existing strategy by its ID.
        Updates trade size (type and value), leverage, SL percentage, TP percentage,
        and auto long/short toggles.
        """
        for asset in self.assets:
            if asset.id == asset_id:
                updated = False
                if new_size_type is not None and new_size_value is not None:
                    asset.change_txn_parameters(new_size_type, new_size_value)
                    updated = True
                    print(f"Strategy ID {asset_id}: Trade size updated to {new_size_value} ({new_size_type})")
                if new_leverage is not None:
                    with lock: # Ensure thread-safe leverage setting
                        self.hyperliquidBot.set_leverage(asset.rawAssetName, new_leverage)
                    asset.leverage = new_leverage
                    updated = True
                    print(f"Strategy ID {asset_id}: Leverage updated to {new_leverage}x")
                if new_sl_percentage is not None:
                    asset.set_sl(new_sl_percentage > 0, new_sl_percentage)
                    updated = True
                    print(f"Strategy ID {asset_id}: Stop-Loss percentage updated to {new_sl_percentage}%")
                if new_tp_percentage is not None:
                    asset.set_tp(new_tp_percentage > 0, new_tp_percentage)
                    updated = True
                    print(f"Strategy ID {asset_id}: Take-Profit percentage updated to {new_tp_percentage}%")
                if new_auto_long_enabled is not None: # New: Update auto long
                    asset.auto_long_enabled = new_auto_long_enabled
                    updated = True
                    print(f"Strategy ID {asset_id}: Auto Long set to {new_auto_long_enabled}")
                if new_auto_short_enabled is not None: # New: Update auto short
                    asset.auto_short_enabled = new_auto_short_enabled
                    updated = True
                    print(f"Strategy ID {asset_id}: Auto Short set to {new_auto_short_enabled}")
                
                if updated:
                    self._save_strategies_to_config()
                    return True
                return False # No parameters were updated
        return False # Strategy not found

    def bulk_edit_strategies(self, param: str, value: Any) -> int:
        """
        Edits a specified parameter for all active strategies.
        Args:
            param (str): The parameter to edit ('size', 'leverage', 'timeframe', 'stop_loss_percentage', 'take_profit_percentage', 'auto_long_enabled', 'auto_short_enabled').
                         For 'size', value should be a dict {'type': str, 'value': float}.
            value (Any): The new value for the parameter.
        Returns:
            int: The number of strategies successfully updated.
        """
        updated_count = 0
        for asset in self.assets:
            try:
                if param == 'size':
                    if isinstance(value, dict) and 'type' in value and 'value' in value:
                        asset.change_txn_parameters(value['type'], value['value'])
                        print(f"Strategy ID {asset.id}: Trade size updated to {value['value']} ({value['type']})")
                    else:
                        print(f"Invalid value format for bulk editing size: {value}")
                        continue
                elif param == 'leverage':
                    with lock:
                        self.hyperliquidBot.set_leverage(asset.rawAssetName, value)
                    asset.leverage = value
                    print(f"Strategy ID {asset.id}: Leverage updated to {value}x")
                elif param == 'timeframe':
                    asset.change_timeframe(value)
                    print(f"Strategy ID {asset.id}: Timeframe updated to {value}")
                elif param == 'stop_loss_percentage':
                    asset.set_sl(value > 0, value)
                    print(f"Strategy ID {asset.id}: Stop-Loss percentage updated to {value}%")
                elif param == 'take_profit_percentage':
                    asset.set_tp(value > 0, value)
                    print(f"Strategy ID {asset.id}: Take-Profit percentage updated to {value}%")
                elif param == 'auto_long_enabled': # New: Bulk edit auto long
                    asset.auto_long_enabled = value
                    print(f"Strategy ID {asset.id}: Auto Long set to {value}")
                elif param == 'auto_short_enabled': # New: Bulk edit auto short
                    asset.auto_short_enabled = value
                    print(f"Strategy ID {asset.id}: Auto Short set to {value}")
                else:
                    print(f"Unknown parameter for bulk edit: {param}")
                    continue
                
                updated_count += 1
            except Exception as e:
                print(f"Error updating {param} for strategy ID {asset.id}: {e}")
        
        if updated_count > 0:
            self._save_strategies_to_config()
        return updated_count

    def sync_strategy(self, source_id: int, target_coins: List[str]) -> Tuple[int, List[str]]:
        """
        Copies the configuration from a source strategy to multiple target coins.
        For each target coin, it either updates an existing matching strategy
        or creates a new one.
        Args:
            source_id (int): The ID of the strategy to copy from.
            target_coins (List[str]): A list of coin tickers to apply the strategy to.
        Returns:
            Tuple[int, List[str]]: A tuple containing the number of successfully synced strategies
                                    and a list of target coins that failed to sync.
        """
        source_strategy_config = None
        for asset in self.assets:
            if asset.id == source_id:
                source_strategy_config = asset.to_dict()
                break
        
        if source_strategy_config is None:
            print(f"Source strategy with ID {source_id} not found.")
            return 0, target_coins # All target coins failed as source not found

        synced_count = 0
        failed_coins = []

        for target_coin in target_coins:
            target_coin_upper = target_coin.upper()
            
            # Check if a strategy with the same asset, timeframe, and strategy type already exists
            existing_target_asset = None
            for asset in self.assets:
                if (asset.rawAssetName == target_coin_upper and 
                    asset.tf == source_strategy_config['tf'] and
                    asset.strategy_class == STRATEGIES.get(source_strategy_config['strategy_name'])):
                    existing_target_asset = asset
                    break
            
            if existing_target_asset:
                try:
                    # Update existing strategy's parameters
                    existing_target_asset.change_txn_parameters(source_strategy_config['size_type'], source_strategy_config['size_value'])
                    with lock:
                        self.hyperliquidBot.set_leverage(existing_target_asset.rawAssetName, source_strategy_config['leverage'])
                    existing_target_asset.leverage = source_strategy_config['leverage']
                    existing_target_asset.set_sl(source_strategy_config['set_sl'], source_strategy_config['sl_percentage'])
                    existing_target_asset.set_tp(source_strategy_config['set_tp'], source_strategy_config['tp_percentage'])
                    existing_target_asset.auto_long_enabled = source_strategy_config.get('auto_long_enabled', True) # New: Sync auto long
                    existing_target_asset.auto_short_enabled = source_strategy_config.get('auto_short_enabled', True) # New: Sync auto short
                    
                    print(f"Strategy for {target_coin_upper} (ID: {existing_target_asset.id}) updated with configuration from ID {source_id}.")
                    synced_count += 1
                except Exception as e:
                    print(f"Error updating existing strategy for {target_coin_upper}: {e}")
                    failed_coins.append(target_coin)
            else:
                # Create a new strategy
                try:
                    new_id = self.addAsset(
                        asset=target_coin_upper,
                        tf=source_strategy_config['tf'],
                        set_sl=source_strategy_config['set_sl'],
                        sl_percentage=source_strategy_config['sl_percentage'],
                        set_tp=source_strategy_config['set_tp'],
                        tp_percentage=source_strategy_config['tp_percentage'],
                        size_type=source_strategy_config['size_type'],
                        size_value=source_strategy_config['size_value'],
                        leverage=source_strategy_config['leverage'],
                        strategy_name=source_strategy_config['strategy_name'],
                        auto_long_enabled=source_strategy_config.get('auto_long_enabled', True), # New: Pass auto long
                        auto_short_enabled=source_strategy_config.get('auto_short_enabled', True) # New: Pass auto short
                    )
                    if new_id is not None:
                        print(f"New strategy for {target_coin_upper} created with ID {new_id} from source ID {source_id}.")
                        synced_count += 1
                    else:
                        print(f"Failed to create new strategy for {target_coin_upper} (addAsset returned None).\nIt might already exist with the same configuration.")
                        failed_coins.append(target_coin)
                except Exception as e:
                    print(f"Error creating new strategy for {target_coin_upper}: {e}")
                    failed_coins.append(target_coin)
        
        if synced_count > 0:
            self._save_strategies_to_config()
        return synced_count, failed_coins

    def get_strategy_config_by_id(self, asset_id: int) -> Optional[Dict[str, Any]]:
        """
        Retrieves the configuration dictionary for a strategy by its ID.
        """
        for asset in self.assets:
            if asset.id == asset_id:
                return asset.to_dict()
        return None

    def pause_all_strategies(self):
        """Sets the paused flag to True for all running strategies."""
        with lock:
            for asset in self.assets:
                asset.paused = True
        print("All strategies have been paused.")

    def resume_all_strategies(self):
        """Sets the paused flag to False for all running strategies."""
        with lock:
            for asset in self.assets:
                asset.paused = False
        print("All strategies have been resumed.")

    def _set_auto_long_toggle_single(self, asset_id: int, enable: bool) -> bool:
        """Internal method to enable or disable auto long for a single specific strategy."""
        for asset in self.assets:
            if asset.id == asset_id:
                asset.auto_long_enabled = enable
                print(f"Strategy ID {asset_id}: Auto Long set to {enable}.")
                return True
        return False

    def set_auto_long_toggles(self, asset_ids: List[int], enable: bool) -> Tuple[List[int], List[int]]:
        """Enables or disables auto long for multiple strategies."""
        updated_ids = []
        failed_ids = []
        for asset_id in asset_ids:
            if self._set_auto_long_toggle_single(asset_id, enable):
                updated_ids.append(asset_id)
            else:
                failed_ids.append(asset_id)
        if updated_ids:
            self._save_strategies_to_config()
        return updated_ids, failed_ids

    def _set_auto_short_toggle_single(self, asset_id: int, enable: bool) -> bool:
        """Internal method to enable or disable auto short for a single specific strategy."""
        for asset in self.assets:
            if asset.id == asset_id:
                asset.auto_short_enabled = enable
                print(f"Strategy ID {asset_id}: Auto Short set to {enable}.")
                return True
        return False

    def set_auto_short_toggles(self, asset_ids: List[int], enable: bool) -> Tuple[List[int], List[int]]:
        """Enables or disables auto short for multiple strategies."""
        updated_ids = []
        failed_ids = []
        for asset_id in asset_ids:
            if self._set_auto_short_toggle_single(asset_id, enable):
                updated_ids.append(asset_id)
            else:
                failed_ids.append(asset_id)
        if updated_ids:
            self._save_strategies_to_config()
        return updated_ids, failed_ids
