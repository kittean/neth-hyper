from hyperliquid.utils import constants
import example_utils
import ccxt
import json
import os
import time
from typing import Optional, List, Dict, Any
import requests
from math import log10, floor
from datetime import datetime, timedelta
from dotenv import load_dotenv
import pandas as pd
import pandas_ta as ta # Import pandas_ta for ATR calculation

# A list of assets that have special naming conventions on Hyperliquid
specialAssets = ["PEPE", "SHIB", "FLOKI", "BONK"]

class HyperLiquidExecutionService:
    def __init__(self):
        """
        Initializes the execution service, setting up connections to Hyperliquid
        and the specified crypto exchange.
        """
        load_dotenv()
        self.address, self.info, self.exchange = example_utils.setup(constants.MAINNET_API_URL, skip_ws=True)
        
        # Load exchange and Telegram configuration from .env file
        exchange_name = os.getenv("EXCHANGE", "bybit").lower()
        self.telegram_bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
        self.telegram_chat_id = os.getenv("TELEGRAM_CHAT_ID")
        
        if not self.telegram_bot_token or not self.telegram_chat_id:
            raise ValueError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set in .env")

        # Initialize the CCXT exchange instance
        if hasattr(ccxt, exchange_name):
            self.ex = getattr(ccxt, exchange_name)()
        else:
            print(f"Invalid exchange '{exchange_name}' in .env file. Defaulting to bybit.")
            self.ex = ccxt.bybit()
        
        self.infoBook = self._get_info_for_all()
        print("Hyperliquid execution service loaded.")

    def _send_telegram_notification(self, message: str):
        """Sends a message to the configured Telegram chat."""
        try:
            url = f"https://api.telegram.org/bot{self.telegram_bot_token}/sendMessage"
            payload = {
                'chat_id': self.telegram_chat_id,
                'text': message,
                'parse_mode': 'Markdown'
            }
            response = requests.post(url, json=payload)
            if response.status_code != 200:
                print(f"Error sending Telegram message: {response.text}")
        except Exception as e:
            print(f"An exception occurred while sending Telegram message: {e}")

    def get_last_price(self, rawAssetName: str) -> Optional[float]:
        """Fetches the last traded price for a given asset."""
        symbol = rawAssetName.upper() + "USDT"
        for _ in range(5): # Retry logic
            try:
                ticker = self.ex.fetch_ticker(symbol)
                return ticker["last"]
            except Exception as e:
                print(f"Cannot get last price for {symbol}: {e}. Retrying...")
                time.sleep(10)
        self._send_telegram_notification(f"🚨 *Critical Error* 🚨\nCould not fetch price for `{symbol}` after multiple retries.")
        return None

    def get_market_overview(self, coin_list: List[str]) -> Dict[str, List[Dict[str, Any]]]:
        """
        Fetches current market data (price, 24h change, 24h volume) for a list of coins
        and categorizes them into top gainers, losers, and high volume.
        """
        all_tickers_data = []
        for coin in coin_list:
            symbol = coin.upper() + "/USDT" # Use standard CCXT symbol format
            try:
                ticker = self.ex.fetch_ticker(symbol)
                all_tickers_data.append({
                    'coin': coin.upper(),
                    'current_price': ticker.get('last'),
                    '24h_change_percent': ticker.get('percentage'),
                    '24h_volume_usdt': ticker.get('quoteVolume') # Or baseVolume * last for USDT volume
                })
            except Exception as e:
                print(f"Error fetching market data for {coin}: {e}")
                all_tickers_data.append({
                    'coin': coin.upper(),
                    'current_price': None,
                    '24h_change_percent': None,
                    '24h_volume_usdt': None
                })
        
        # Filter out assets with missing data for sorting
        valid_data = [d for d in all_tickers_data if d['24h_change_percent'] is not None and d['24h_volume_usdt'] is not None]

        # Sort for top gainers, losers, and volume
        top_gainers = sorted(valid_data, key=lambda x: x['24h_change_percent'], reverse=True)[:5]
        top_losers = sorted(valid_data, key=lambda x: x['24h_change_percent'])[:5]
        high_volume = sorted(valid_data, key=lambda x: x['24h_volume_usdt'], reverse=True)[:5]

        return {
            'all_data': all_tickers_data, # Keep all data for general overview if needed
            'top_gainers': top_gainers,
            'top_losers': top_losers,
            'high_volume': high_volume
        }

    def get_full_market_scan(self) -> Dict[str, List[Dict[str, Any]]]:
        """
        Fetches and categorizes all market data from Hyperliquid.
        Returns a dictionary of lists: top_gainers, top_losers, top_volume.
        """
        all_market_data = []
        try:
            all_tickers = self.ex.fetch_tickers()
            hyperliquid_assets = {asset['name'] for asset in self.infoBook}

            for symbol, ticker_data in all_tickers.items():
                clean_symbol = symbol.split(':')[0]
                if clean_symbol.endswith('/USDT'):
                    coin_name = clean_symbol.split('/')[0]
                    if coin_name in hyperliquid_assets or self.get_asset_name(coin_name) in hyperliquid_assets:
                        # Ensure essential data is present before adding
                        if ticker_data.get('last') and ticker_data.get('percentage') and ticker_data.get('quoteVolume'):
                            all_market_data.append({
                                'coin': coin_name,
                                'current_price': ticker_data.get('last'),
                                '24h_change_percent': ticker_data.get('percentage'),
                                '24h_volume_usdt': ticker_data.get('quoteVolume')
                            })

        except Exception as e:
            print(f"Error fetching full market scan: {e}")
            self._send_telegram_notification("⚠️ Could not fetch full market data.")
            return {}

        # Create sorted lists for each category
        top_gainers = sorted(all_market_data, key=lambda x: x['24h_change_percent'], reverse=True)
        top_losers = sorted(all_market_data, key=lambda x: x['24h_change_percent'])
        top_volume = sorted(all_market_data, key=lambda x: x['24h_volume_usdt'], reverse=True)

        return {
            'gainers': top_gainers,
            'losers': top_losers,
            'volume': top_volume
        }

    def get_asset_volatility(self, rawAssetName: str, timeframe: str = '1h', length: int = 14) -> Optional[float]:
        """
        Calculates the Average True Range (ATR) for a given asset and timeframe.
        ATR is a measure of volatility.
        """
        symbol = rawAssetName.upper() + "/USDT"
        try:
            ohlcv = self.ex.fetch_ohlcv(symbol, timeframe=timeframe, limit=length + 10) # Fetch enough data for ATR calculation
            if not ohlcv:
                return None
            df = pd.DataFrame(ohlcv, columns=['timestamp', 'Open', 'High', 'Low', 'Close', 'Volume'])
            
            # Calculate ATR using pandas_ta
            atr_series = ta.atr(df['High'], df['Low'], df['Close'], length=length)
            
            # Return the latest ATR value
            return atr_series.iloc[-1]
        except Exception as e:
            print(f"Error fetching OHLCV or calculating ATR for {symbol} ({timeframe}): {e}")
            return None

    def scan_volatility(self, coin_list: List[str], timeframe: str = '1h', length: int = 14) -> List[Dict[str, Any]]:
        """
        Scans a list of coins and returns their volatility (ATR).
        """
        volatility_data = []
        for coin in coin_list:
            atr = self.get_asset_volatility(coin, timeframe, length)
            if atr is not None:
                volatility_data.append({'coin': coin, 'atr': atr})
        
        # Sort by ATR (lowest to highest for less volatile, highest to lowest for most volatile)
        return sorted(volatility_data, key=lambda x: x['atr'], reverse=True)

    def get_ai_trade_suggestions(self, timeframe: str = '1h') -> Dict[str, List[Dict[str, Any]]]:
        """
        Analyzes the top 20 most active coins by volume to suggest trades.
        """
        long_candidates = []
        short_candidates = []
        max_score = 7  # Maximum possible score in our model

        # Get the top 20 coins by 24h volume
        market_data = self.get_full_market_scan()
        if not market_data.get('volume'):
            return {"longs": [], "shorts": []}
        
        coin_list = [market['coin'] for market in market_data['volume'][:20]]

        for coin in coin_list:
            symbol = f"{coin.upper()}/USDT"
            try:
                # 1. Fetch Data
                ohlcv = self.ex.fetch_ohlcv(symbol, timeframe=timeframe, limit=300)
                if len(ohlcv) < 50: continue # Need enough data
                
                df = pd.DataFrame(ohlcv, columns=['timestamp', 'Open', 'High', 'Low', 'Close', 'Volume'])
                
                # 2. Calculate Indicators
                df.ta.ema(length=50, append=True)
                df.ta.ema(length=200, append=True)
                df.ta.macd(append=True)
                df.ta.rsi(append=True)
                df.ta.supertrend(length=10, multiplier=3, append=True)
                df.ta.adx(append=True)
                df.ta.atr(append=True)

                # Get the latest values
                latest = df.iloc[-1]
                prev = df.iloc[-2]

                # 3. Scoring Logic
                long_score = 0
                short_score = 0

                # EMA Trend (Max 2 points)
                if latest['EMA_50'] > latest['EMA_200']:
                    long_score += 1
                    if latest['Close'] > latest['EMA_50']:
                        long_score += 1
                if latest['EMA_50'] < latest['EMA_200']:
                    short_score += 1
                    if latest['Close'] < latest['EMA_50']:
                        short_score += 1

                # MACD Momentum (Max 2 points)
                if latest['MACD_12_26_9'] > latest['MACDs_12_26_9'] and latest['MACDh_12_26_9'] > prev['MACDh_12_26_9']:
                    long_score += 2
                if latest['MACD_12_26_9'] < latest['MACDs_12_26_9'] and latest['MACDh_12_26_9'] < prev['MACDh_12_26_9']:
                    short_score += 2
                
                # RSI (Max 1 point)
                if latest['RSI_14'] < 65: long_score += 1
                if latest['RSI_14'] > 35: short_score += 1
                
                # Supertrend (Max 1 point)
                if latest['SUPERTd_10_3.0'] == 1: long_score += 1
                if latest['SUPERTd_10_3.0'] == -1: short_score += 1

                # ADX Trend Strength (Max 1 point)
                if latest['ADX_14'] > 20:
                    if latest['DMP_14'] > latest['DMN_14']: long_score += 1
                    if latest['DMN_14'] > latest['DMP_14']: short_score += 1

                # 4. Calculate Confidence and Potential
                long_confidence = (long_score / max_score) * 100
                short_confidence = (short_score / max_score) * 100
                potential = (latest['ATRr_14'] / latest['Close']) * 100

                # 5. Add to candidates list if confidence is high enough
                if long_confidence >= 55:
                    long_candidates.append({
                        "coin": coin,
                        "confidence": int(long_confidence),
                        "potential": round(potential, 2)
                    })
                
                if short_confidence >= 55:
                    short_candidates.append({
                        "coin": coin,
                        "confidence": int(short_confidence),
                        "potential": round(potential, 2)
                    })

            except Exception as e:
                print(f"Could not analyze {symbol} for AI suggestions: {e}")

        # Sort candidates by confidence
        sorted_longs = sorted(long_candidates, key=lambda x: x['confidence'], reverse=True)
        sorted_shorts = sorted(short_candidates, key=lambda x: x['confidence'], reverse=True)

        return {"longs": sorted_longs, "shorts": sorted_shorts}

    def get_asset_name(self, rawAssetName: str) -> str:
        """Converts a raw asset name to the Hyperliquid format (e.g., PEPE -> kPEPE)."""
        rawAssetName = rawAssetName.upper()
        if rawAssetName in specialAssets:
            return "k" + rawAssetName
        return rawAssetName

    def get_amtofopenpositions(self, rawAssetName : str):
        """Gets the number of open positions for a specific asset."""
        AssetName = self.get_asset_name(rawAssetName)
        openPositions = self.get_allOpenPositionsTicker()
        return openPositions.count(AssetName)

    def set_leverage(self, rawAssetName: str, leverage: int):
        """Sets the leverage for a given asset."""
        AssetName = self.get_asset_name(rawAssetName)
        res = self.exchange.update_leverage(leverage, AssetName, False)
        # Removed Telegram notification from here as per user request
        # if res["status"] == "ok":
        #     self._send_telegram_notification(f"✅ Leverage for `{rawAssetName}` set to `{leverage}x`.")
        # else:
        #     self._send_telegram_notification(f"⚠️ Error setting leverage for `{rawAssetName}`:\n`{res['response']}`")
        return res

    def get_margin_summary(self):
        """Retrieves the margin summary for the account."""
        user_state = self.info.user_state(self.address)
        return user_state["marginSummary"]

    def get_all_open_orders(self):
        """Retrieves all open orders for the account."""
        return self.info.open_orders(self.address)

    def get_all_open_positions(self):
        """Retrieves all open positions for the account."""
        user_state = self.info.user_state(self.address)
        return user_state["assetPositions"]
    
    def get_allOpenPositionsTicker(self) -> list:
        """Returns a list of tickers for all open positions."""
        res = self.get_all_open_positions()
        return [p['position']['coin'] for p in res]

    def _get_info_for_all(self):
        """Fetches metadata for all available assets on Hyperliquid."""
        url = "https://api.hyperliquid.xyz/info"
        headers = {"Content-Type": "application/json"}
        body = {"type": "meta"}
        res = requests.post(url, headers=headers, data=json.dumps(body))
        return res.json()['universe']

    def get_info_forAsset(self, rawAssetName: str):
        """Gets metadata for a specific asset."""
        AssetName = self.get_asset_name(rawAssetName)
        for asset in self.infoBook:
            if asset['name'] == AssetName:
                return asset
        return None

    def get_correct_price(self, AssetName: str, price: float) -> float:
        """Adjusts price for special assets (e.g., k-assets)."""
        if AssetName.startswith("k"):
            return price * 1000
        return float(price)

    def round_to_5_sig_digs(self, x: float) -> float:
        """Rounds a number to 5 significant digits."""
        if x == 0:
            return 0
        return round(x, -int(floor(log10(abs(x)))) + 4)

    def set_tp(self, AssetName: str, tpPrice: float, assetAmount: float, is_buy: bool):
        """Sets a take-profit order."""
        tpPrice = self.round_to_5_sig_digs(tpPrice)
        tpPrice = round(tpPrice, 6)
        order_type = {"trigger": {"triggerPx": tpPrice, "isMarket": True, "tpsl": "tp"}}
        result = self.exchange.order(AssetName, is_buy, assetAmount, tpPrice, order_type, reduce_only=True)
        
        if result["status"] == "ok" and result["response"]["data"]["statuses"]:
            status = result["response"]["data"]["statuses"][0]
            if "resting" in status:
                oid = status["resting"]["oid"]
                self._send_telegram_notification(f"✅ TP set for `{AssetName}` at `{tpPrice}`. OID: `{oid}`")
            else:
                self._send_telegram_notification(f"⚠️ Error setting TP for `{AssetName}`:\n`{status.get('error', 'Unknown error')}`")
        else:
            self._send_telegram_notification(f"⚠️ Failed to set TP for `{AssetName}`.\n`{result.get('response', 'No response')}`")

    def set_sl(self, AssetName: str, slPrice: float, assetAmount: float, is_buy: bool):
        """Sets a stop-loss order."""
        slPrice = self.round_to_5_sig_digs(slPrice)
        slPrice = round(slPrice, 6)
        order_type = {"trigger": {"triggerPx": slPrice, "isMarket": True, "tpsl": "sl"}}
        result = self.exchange.order(AssetName, is_buy, assetAmount, slPrice, order_type, reduce_only=True)

        if result["status"] == "ok" and result["response"]["data"]["statuses"]:
            status = result["response"]["data"]["statuses"][0]
            if "resting" in status:
                oid = status["resting"]["oid"]
                self._send_telegram_notification(f"✅ SL set for `{AssetName}` at `{slPrice}`. OID: `{oid}`")
            else:
                self._send_telegram_notification(f"⚠️ Error setting SL for `{AssetName}`:\n`{status.get('error', 'Unknown error')}`")
        else:
            self._send_telegram_notification(f"⚠️ Failed to set SL for `{AssetName}`.\n`{result.get('response', 'No response')}`")
            return None

    def place_market_order(self, rawAssetName: str, is_buy: bool, assetamount: float) -> Optional[float]:
        """Places a market order."""
        AssetName = self.get_asset_name(rawAssetName)
        
        # Get current price to set a reasonable limit for market order (slippage protection)
        current_price = self.get_last_price(rawAssetName)
        if current_price is None:
            self._send_telegram_notification(f"⚠️ Could not get current price for `{rawAssetName}` to place market order.")
            return None

        # Set a limit price slightly away from the current price (e.g., 0.5% slippage tolerance)
        slippage_percentage = 0.005 
        limit_price = current_price * (1 + slippage_percentage) if is_buy else current_price * (1 - slippage_percentage)
        limit_price = self.round_to_5_sig_digs(limit_price) # Round to appropriate precision

        order_result = self.exchange.market_open(AssetName, is_buy, assetamount, limit_price) # Use calculated limit_price
        
        if order_result["status"] == "ok":
            status = order_result["response"]["data"]["statuses"][0]
            if "filled" in status:
                filled = status["filled"]
                side = "Bought" if is_buy else "Sold"
                emoji = "🟢" if is_buy else "🔴"
                pos_size = float(filled["totalSz"]) * float(filled["avgPx"])
                
                self._send_telegram_notification(
                    f"{emoji} Market {side} `{rawAssetName}`.\n"
                    f"Filled: `{filled['totalSz']}` @ `{filled['avgPx']}`\n"
                    f"Position Size: `${pos_size:,.2f}`"
                )
                return float(filled["totalSz"])
            else:
                self._send_telegram_notification(f"⚠️ Market order error for `{rawAssetName}`:\n`{status.get('error', 'Unknown error')}`")
                return None
        else:
            self._send_telegram_notification(f"⚠️ Failed to place market order for `{rawAssetName}`:\n`{order_result.get('response', 'No response')}`")
            return None

    def place_limit_order(self, rawAssetName: str, is_buy: bool, assetAmount: float, price: float, reduce_only: bool) -> Optional[str]:
        """Places a limit order."""
        AssetName = self.get_asset_name(rawAssetName)
        price = self.round_to_5_sig_digs(price)
        price = round(price, 6) # Ensure correct precision

        order_type = {"limit": {"tif": "Gtc"}} # Good-Till-Cancelled
        result = self.exchange.order(AssetName, is_buy, assetAmount, price, order_type, reduce_only=reduce_only)

        if result["status"] == "ok" and result["response"]["data"]["statuses"]:
            status = result["response"]["data"]["statuses"][0]
            if "resting" in status:
                oid = status["resting"]["oid"]
                side = "Buy" if is_buy else "Sell"
                self._send_telegram_notification(
                    f"📝 Limit {side} order placed for `{rawAssetName}`.\n"
                    f"Amount: `{assetAmount}` @ `{price}`. OID: `{oid}`"
                )
                return oid
            else:
                self._send_telegram_notification(f"⚠️ Error placing limit order for `{rawAssetName}`:\n`{status.get('error', 'Unknown error')}`")
                return None
        else:
            self._send_telegram_notification(f"⚠️ Failed to place limit order for `{rawAssetName}`.\n`{result.get('response', 'No response')}`")
            return None

    def cancel_order(self, rawAssetName: str, oid: int) -> bool:
        """Cancels an open order by its ID."""
        AssetName = self.get_asset_name(rawAssetName)
        result = self.exchange.cancel_order(AssetName, oid)

        if result["status"] == "ok":
            self._send_telegram_notification(f"🗑️ Order `{oid}` for `{rawAssetName}` cancelled successfully.")
            return True
        else:
            self._send_telegram_notification(f"⚠️ Failed to cancel order `{oid}` for `{rawAssetName}`:\n`{result.get('response', 'No response')}`")
            return False

    def generate_order(self, rawAssetName: str, size_value: float, size_type: str, is_long: bool, 
                       setSl: bool = False, sl_percentage: Optional[float] = None, 
                       setTp: bool = False, tp_percentage: Optional[float] = None):
        """
        Generates and places a market order, optionally with a stop-loss and take-profit.
        Trade size can be a USDT amount or a percentage of the total account balance.
        SL/TP are set as percentages.
        """
        AssetName = self.get_asset_name(rawAssetName)
        current_price = self.get_last_price(rawAssetName)
        if current_price is None:
            return

        current_price = self.get_correct_price(AssetName, current_price)

        # Calculate actual USDT amount based on size_type
        actual_usdt_amount = size_value
        if size_type == 'percentage_of_balance':
            total_balance = self.get_totalAccValue() # Get current account balance
            actual_usdt_amount = (total_balance * size_value) / 100.0
            if actual_usdt_amount <= 0:
                self._send_telegram_notification(f"⚠️ Calculated USDT amount is zero or negative for `{rawAssetName}`. Order not placed.")
                return

        info = self.get_info_forAsset(rawAssetName)
        if info is None:
            self._send_telegram_notification(f"⚠️ Could not get asset info for `{rawAssetName}`. Order not placed.")
            return

        szDecimal = info['szDecimals']
        assetAmount = actual_usdt_amount / current_price
        assetAmount = round(assetAmount, szDecimal)
        
        if szDecimal == 0:
            assetAmount = int(assetAmount)
        
        if assetAmount == 0:
            self._send_telegram_notification(f"⚠️ Asset amount is 0 for `{AssetName}`. Order not placed.")
            return
        
        filled_amount = self.place_market_order(rawAssetName, is_long, assetAmount)
        
        if filled_amount is not None:
            # Calculate SL price based on percentage
            calculated_sl_price = None
            if setSl and sl_percentage is not None and sl_percentage > 0:
                if is_long:
                    calculated_sl_price = current_price * (1 - (sl_percentage / 100.0))
                else: # Short position
                    calculated_sl_price = current_price * (1 + (sl_percentage / 100.0))
                
                # Basic validation for SL price
                if (is_long and calculated_sl_price >= current_price) or \
                   (not is_long and calculated_sl_price <= current_price):
                    self._send_telegram_notification(f"⚠️ Calculated SL price ({calculated_sl_price:,.4f}) for `{rawAssetName}` is invalid (too close or on wrong side). SL not set.")
                    calculated_sl_price = None # Do not set SL

            # Calculate TP price based on percentage
            calculated_tp_price = None
            if setTp and tp_percentage is not None and tp_percentage > 0:
                if is_long:
                    calculated_tp_price = current_price * (1 + (tp_percentage / 100.0))
                else: # Short position
                    calculated_tp_price = current_price * (1 - (tp_percentage / 100.0))

                # Basic validation for TP price
                if (is_long and calculated_tp_price <= current_price) or \
                   (not is_long and calculated_tp_price >= current_price):
                    self._send_telegram_notification(f"⚠️ Calculated TP price ({calculated_tp_price:,.4f}) for `{rawAssetName}` is invalid (too close or on wrong side). TP not set.")
                    calculated_tp_price = None # Do not set TP

            if calculated_sl_price is not None:
                # For SL, is_buy is opposite of is_long (to close the position)
                self.set_sl(AssetName, calculated_sl_price, filled_amount, not is_long)
            if calculated_tp_price is not None:
                # For TP, is_buy is opposite of is_long (to close the position)
                self.set_tp(AssetName, calculated_tp_price, filled_amount, not is_long)

    def close_position(self, rawAssetName: str):
        """Closes a specific open position and records trade exit."""
        AssetName = self.get_asset_name(rawAssetName)
        
        # Find the open position to get details for PnL calculation
        user_state = self.info.user_state(self.address)
        open_positions = user_state["assetPositions"]
        
        current_position = None
        for p in open_positions:
            if p['position']['coin'] == AssetName and float(p['position']['szi']) != 0:
                current_position = p['position']
                break

        if not current_position:
            self._send_telegram_notification(f"ℹ️ No open position found for `{rawAssetName}` to close.")
            return
            
        order_result = self.exchange.market_close(AssetName)
        if order_result["status"] == "ok":
            status = order_result["response"]["data"]["statuses"][0]
            if "filled" in status:
                filled = status["filled"]
                self._send_telegram_notification(f"✅ Closed position for `{rawAssetName}`. Filled `{filled['totalSz']}` @ `{filled['avgPx']}`")
            else:
                self._send_telegram_notification(f"⚠️ Error closing `{rawAssetName}`:\n`{status.get('error', 'Unknown error')}`")
        else:
            self._send_telegram_notification(f"⚠️ Failed to close position for `{rawAssetName}`:\n`{order_result.get('response', 'No response')}`")

    def close_all_positions(self):
        """Closes all open positions."""
        open_positions_tickers = self.get_allOpenPositionsTicker()
        if not open_positions_tickers:
            self._send_telegram_notification("ℹ️ No open positions to close.")
            return

        for ticker in open_positions_tickers:
            self.close_position(ticker) # Re-use the single close logic
        self._send_telegram_notification("✅ All open positions have been closed.")
        
    def get_totalAccValue(self) -> float:
        """Gets the total account value."""
        try:
            user_state = self.info.user_state(self.address)
            account_value = user_state.get("marginSummary", {}).get("accountValue", 0.0)
            return float(account_value)
        except Exception as e:
            print(f"Error fetching total account value: {e}")
            return 0.0

    def get_available_margin(self) -> float:
        """Gets the current available margin in USDT."""
        try:
            user_state = self.info.user_state(self.address)
            # Use .get() with a default value to prevent KeyError
            available_margin = user_state.get("marginSummary", {}).get("availableMargin", 0.0)
            return float(available_margin)
        except Exception as e:
            print(f"Error fetching available margin: {e}")
            return 0.0

    def get_max_trade_size_usdt(self, rawAssetName: str, leverage: int) -> float:
        """
        Calculates the maximum possible trade size in USDT for a given asset and leverage,
        considering the total account value as the base collateral.
        This is an estimated value and actual execution might vary due to market conditions.
        """
        try:
            # Use total account value as the basis for max trade size calculation
            total_account_value = self.get_totalAccValue()
            if total_account_value <= 0:
                return 0.0
            
            # Max trade size in USDT = Total Account Value * Leverage
            max_usdt_size = total_account_value * leverage
            return max_usdt_size
        except Exception as e:
            print(f"Error calculating max trade size (using accountValue): {e}")
            return 0.0

    def get_trade_history(self, limit: int = 15) -> List[Dict[str, Any]]:
        """
        Fetches the most recent fills from the Hyperliquid exchange API,
        distinguishing between opening and closing fills.
        """
        try:
            all_fills = self.info.user_fills(self.address)
            if not all_fills:
                return []

            all_fills.sort(key=lambda x: x.get('time', 0), reverse=True)

            processed_fills = []
            for fill in all_fills[:limit]:
                realized_pnl = float(fill.get('pnl', 0)) # This is the field we're currently using
                
                # Check if there's a 'closedPnl' or similar field for realized PnL
                # This is a speculative addition based on user's Hyperliquid UI screenshot
                # This line was causing the PnL to show up correctly.
                # If 'closedPnl' exists and is not None, use its value.
                if 'closedPnl' in fill and fill['closedPnl'] is not None:
                    realized_pnl = float(fill['closedPnl'])
                # If 'pnl' is still the correct field, then the previous debug showed it as 0.0
                # and 'closedPnl' was the missing piece.

                is_closing_trade = realized_pnl != 0

                processed_fills.append({
                    'timestamp': datetime.utcfromtimestamp(fill['time'] / 1000).strftime("%Y-%m-%d %H:%M:%S UTC"),
                    'asset': fill.get('coin', 'N/A'),
                    'direction': "Buy" if fill.get('side') == 'B' else "Sell",
                    'type': "Close" if is_closing_trade else "Open/Modify",
                    'price': float(fill.get('px', 0)),
                    'size_asset': float(fill.get('sz', 0)),
                    'size_usdt': float(fill.get('sz', 0)) * float(fill.get('px', 0)),
                    'pnl_realized': realized_pnl,
                    'fee': float(fill.get('fee', 0)),
                    'order_id': fill.get('oid', 'N/A')
                })
            
            return processed_fills
        except Exception as e:
            print(f"Error fetching trade history from Hyperliquid API: {e}")
            self._send_telegram_notification(f"⚠️ Error fetching trade history from Hyperliquid: `{e}`")
            return []

    def get_overall_pnl(self, period: str) -> Dict[str, Any]:
        """
        Calculates overall PnL for a given period by fetching all user fills from the Hyperliquid API.
        Period can be 'today', 'this_week', 'this_month', 'all_time'.
        This function is now timezone-aware and uses UTC for all comparisons.
        """
        try:
            all_fills = self.info.user_fills(self.address)
            if not all_fills:
                return {'total_pnl': 0, 'total_trades': 0, 'winning_trades': 0, 'losing_trades': 0, 'win_rate': 0}

            # Use UTC for all time comparisons to avoid timezone issues.
            now_utc = datetime.utcnow()
            
            fills_in_period = []
            for fill in all_fills:
                # Explicitly create a UTC datetime object from the timestamp.
                fill_time_utc = datetime.utcfromtimestamp(fill['time'] / 1000)
                
                if period == 'all_time':
                    fills_in_period.append(fill)
                elif period == 'today' and fill_time_utc.date() == now_utc.date():
                    fills_in_period.append(fill)
                elif period == 'this_week':
                    # Week starts on Monday (weekday()==0)
                    start_of_week = now_utc - timedelta(days=now_utc.weekday())
                    if fill_time_utc.date() >= start_of_week.date():
                        fills_in_period.append(fill)
                elif period == 'this_month' and fill_time_utc.month == now_utc.month and fill_time_utc.year == now_utc.year:
                    fills_in_period.append(fill)

            # Calculate stats from the correctly filtered fills
            total_pnl = sum(float(f.get('pnl', 0)) for f in fills_in_period)
            
            # A "trade" is considered closed when a fill has a non-zero PnL
            closed_trades = [f for f in fills_in_period if float(f.get('pnl', 0)) != 0]
            
            winning_trades = sum(1 for f in closed_trades if float(f['pnl']) >= 0)
            losing_trades = sum(1 for f in closed_trades if float(f['pnl']) < 0)
            total_trades_count = len(closed_trades)
            
            win_rate = (winning_trades / total_trades_count * 100) if total_trades_count > 0 else 0

            return {
                'total_pnl': total_pnl,
                'total_trades': total_trades_count,
                'winning_trades': winning_trades,
                'losing_trades': losing_trades,
                'win_rate': win_rate
            }
        except Exception as e:
            print(f"Error calculating overall PnL: {e}")
            self._send_telegram_notification(f"⚠️ Error calculating PnL report: `{e}`")
            return {'total_pnl': 0, 'total_trades': 0, 'winning_trades': 0, 'losing_trades': 0, 'win_rate': 0}

