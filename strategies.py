import pandas as pd
import pandas_ta as ta
from abc import ABC, abstractmethod

class BaseStrategy(ABC):
    """Abstract base class for all trading strategies."""
    def __init__(self, df: pd.DataFrame):
        self.df = df

    @property
    @abstractmethod
    def name(self) -> str:
        """The name of the strategy."""
        pass

    @property
    @abstractmethod
    def description(self) -> str:
        """A description of the strategy and when to use it."""
        pass

    @abstractmethod
    def generate_signals(self) -> pd.Series:
        """
        Generates trading signals.
        Returns a pandas Series with signals: 1 for buy, -1 for sell, 0 for hold.
        """
        pass

class TrendFollowingStrategy(BaseStrategy):
    """
    Trend-following strategy using MACD and a long-period EMA.
    - Buy when MACD crosses above its signal line and price is above the 200 EMA.
    - Sell when MACD crosses below its signal line and price is below the 200 EMA.
    """
    @property
    def name(self) -> str:
        return "Trend Following (MACD + EMA)"

    @property
    def description(self) -> str:
        return (
            "This strategy aims to capture trends using MACD crossovers confirmed by a long-term EMA.\n"
            "*Best Market:* Clearly trending markets (strong uptrends or downtrends). It may perform poorly in choppy or sideways markets."
        )

    def generate_signals(self) -> pd.Series:
        # Calculate indicators
        self.df.ta.macd(close='Close', fast=12, slow=26, signal=9, append=True)
        self.df.ta.ema(close='Close', length=200, append=True)
        
        signals = pd.Series(0, index=self.df.index).copy() # Ensure signals is a copy
        
        # Buy condition
        buy_cond = (self.df['MACD_12_26_9'] > self.df['MACDs_12_26_9']) & \
                   (self.df['MACD_12_26_9'].shift(1) <= self.df['MACDs_12_26_9'].shift(1)) & \
                   (self.df['Close'] > self.df['EMA_200'])
        
        # Sell condition
        sell_cond = (self.df['MACD_12_26_9'] < self.df['MACDs_12_26_9']) & \
                    (self.df['MACD_12_26_9'].shift(1) >= self.df['MACDs_12_26_9'].shift(1)) & \
                    (self.df['Close'] < self.df['EMA_200'])

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class MeanReversionStrategy(BaseStrategy):
    """
    Mean reversion strategy using Bollinger Bands and RSI.
    - Buy when the price touches the lower Bollinger Band and RSI is oversold (< 30).
    - Sell when the price touches the upper Bollinger Band and RSI is overbought (> 70).
    """
    @property
    def name(self) -> str:
        return "Mean Reversion (BBands + RSI)"

    @property
    def description(self) -> str:
        return (
            "This strategy profits from price pullbacks to the mean. It uses Bollinger Bands to identify overextended prices "
            "and RSI to confirm oversold/overbought conditions.\n"
            "*Best Market:* Ranging or sideways markets with clear support and resistance levels. It should be avoided in strong trending markets."
        )

    def generate_signals(self) -> pd.Series:
        # Calculate indicators
        self.df.ta.bbands(close='Close', length=20, std=2, append=True)
        self.df.ta.rsi(close='Close', length=14, append=True)

        signals = pd.Series(0, index=self.df.index).copy() # Ensure signals is a copy

        # Buy condition
        buy_cond = (self.df['Close'] <= self.df['BBL_20_2.0']) & (self.df['RSI_14'] < 30)

        # Sell condition
        sell_cond = (self.df['Close'] >= self.df['BBU_20_2.0']) & (self.df['RSI_14'] > 70)

        signals[buy_cond] = 1
        signals[sell_cond] = -1

        return signals

class BreakoutStrategy(BaseStrategy):
    """
    Breakout strategy using Donchian Channels and ADX for trend strength.
    - Buy on a breakout above the upper Donchian Channel if ADX is high (> 25), indicating a strong trend.
    - Sell on a breakdown below the lower Donchian Channel if ADX is high (> 25).
    """
    @property
    def name(self) -> str:
        return "Breakout (Donchian + ADX)"

    @property
    def description(self) -> str:
        return (
            "This strategy identifies strong price movements breaking out of a defined range (Donchian Channels), "
            "confirmed by ADX indicating trend strength.\n"
            "*Best Market:* Volatile markets that are transitioning from a range into a new trend. Less effective in low-volatility conditions."
        )

    def generate_signals(self) -> pd.Series:
        # Calculate indicators
        self.df.ta.donchian(high='High', low='Low', lower_length=20, upper_length=20, append=True)
        self.df.ta.adx(high='High', low='Low', close='Close', length=14, append=True)

        signals = pd.Series(0, index=self.df.index).copy() # Ensure signals is a copy
        
        # Buy condition
        buy_cond = (self.df['Close'] > self.df['DCU_20_20'].shift(1)) & (self.df['ADX_14'] > 25)

        # Sell condition
        sell_cond = (self.df['Close'] < self.df['DCL_20_20'].shift(1)) & (self.df['ADX_14'] > 25)

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class MomentumStrategy(BaseStrategy):
    """
    Momentum strategy using Stochastic Oscillator and EMA.
    - Buy when the Stochastic %K line crosses above the %D line in an uptrend (price > 50 EMA).
    - Sell when the %K line crosses below the %D line in a downtrend (price < 50 EMA).
    """
    @property
    def name(self) -> str:
        return "Momentum (Stochastic + EMA)"

    @property
    def description(self) -> str:
        return (
            "This strategy identifies the speed and change of price movements using the Stochastic Oscillator, "
            "filtered by an EMA to confirm the overall trend.\n"
            "*Best Market:* Trending markets to catch pullbacks within the trend. Can generate false signals in flat or choppy markets."
        )

    def generate_signals(self) -> pd.Series:
        # Calculate indicators
        self.df.ta.stoch(high='High', low='Low', close='Close', k=14, d=3, append=True)
        self.df.ta.ema(close='Close', length=50, append=True)

        signals = pd.Series(0, index=self.df.index).copy() # Ensure signals is a copy

        # Buy condition
        buy_cond = (self.df['STOCHk_14_3_3'] > self.df['STOCHd_14_3_3']) & \
                   (self.df['STOCHk_14_3_3'].shift(1) <= self.df['STOCHd_14_3_3'].shift(1)) & \
                   (self.df['Close'] > self.df['EMA_50'])

        # Sell condition
        sell_cond = (self.df['STOCHk_14_3_3'] < self.df['STOCHd_14_3_3']) & \
                    (self.df['STOCHk_14_3_3'].shift(1) >= self.df['STOCHd_14_3_3'].shift(1)) & \
                    (self.df['Close'] < self.df['EMA_50'])
        
        signals[buy_cond] = 1
        signals[sell_cond] = -1

        return signals

class VolumeWeightedStrategy(BaseStrategy):
    """
    Volume-weighted strategy using VWAP and a standard EMA for confirmation.
    - Buy on a crossover of a short-term EMA above the VWAP.
    - Sell on a crossover of the short-term EMA below the VWAP.
    """
    @property
    def name(self) -> str:
        return "Volume Weighted (VWAP + EMA)"

    @property
    def description(self) -> str:
        return (
            "This strategy incorporates volume into its decision-making using VWAP, which reflects the true average price "
            "of a security over the trading day, weighted by volume. An EMA crossover confirms the direction.\n"
            "*Best Market:* Intraday trading in high-volume markets to identify institutional activity and true price direction."
        )

    def generate_signals(self) -> pd.Series:
        # Calculate indicators
        self.df.ta.vwap(high='High', low='Low', close='Close', volume='Volume', append=True)
        self.df.ta.ema(close='Close', length=20, append=True)

        signals = pd.Series(0, index=self.df.index).copy() # Ensure signals is a copy

        # Buy condition
        buy_cond = (self.df['EMA_20'] > self.df['VWAP_D']) & (self.df['EMA_20'].shift(1) <= self.df['VWAP_D'].shift(1))

        # Sell condition
        sell_cond = (self.df['EMA_20'] < self.df['VWAP_D']) & (self.df['EMA_20'].shift(1) >= self.df['VWAP_D'].shift(1))

        signals[buy_cond] = 1
        signals[sell_cond] = -1

        return signals



# --- START: 5 NEW BEAR/RED CANDLE STRATEGIES ---

class RedCandleATRBuyTheDipStrategy(BaseStrategy):
    """
    Buys after a significantly large red candle (measured by ATR) when RSI is oversold.
    - Buy when a red candle's body is > 2x ATR and RSI is < 20.
    - Sell when RSI recovers above 40.
    """
    @property
    def name(self) -> str:
        return "Red Candle ATR Dip Buy"

    @property
    def description(self) -> str:
        return (
            "This strategy identifies a sharp drop by looking for a large red candle relative to recent volatility (ATR) "
            "combined with an oversold RSI condition. It aims to buy at a point of potential exhaustion and sell on the initial bounce.\n"
            "*Best Market:* Volatile markets where sharp, fear-driven sell-offs are common."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.atr(length=14, append=True)
        self.df.ta.rsi(length=14, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: Large red candle body + oversold RSI
        buy_cond = (self.df['Open'] > self.df['Close']) & \
                   ((self.df['Open'] - self.df['Close']) > 2 * self.df['ATRr_14']) & \
                   (self.df['RSI_14'] < 20)

        # Sell condition: RSI recovers to a neutral level
        sell_cond = (self.df['RSI_14'] > 40)

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class BollingerBandCrashReversalStrategy(BaseStrategy):
    """
    Buys when the price closes below the lower Bollinger Band.
    - Buy when Close is below the lower Bollinger Band.
    - Sell when Close crosses back above the middle Bollinger Band (the moving average).
    """
    @property
    def name(self) -> str:
        return "Bollinger Band Crash Reversal"

    @property
    def description(self) -> str:
        return (
            "This strategy uses Bollinger Bands to identify statistically significant downward moves. It buys when the price is 'too low' "
            "relative to its recent history and sells when the price reverts back to its short-term mean.\n"
            "*Best Market:* Ranging or moderately trending markets. Avoid in very strong, sustained downtrends where price can 'walk the band'."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.bbands(length=20, std=2, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: Price closes below the lower band
        buy_cond = (self.df['Close'] < self.df['BBL_20_2.0'])

        # Sell condition: Price crosses back above the middle band (mean reversion)
        sell_cond = (self.df['Close'] > self.df['BBM_20_2.0']) & \
                    (self.df['Close'].shift(1) <= self.df['BBM_20_2.0'].shift(1))

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class VolumeClimaxReversalStrategy(BaseStrategy):
    """
    Buys after 3 consecutive red candles where the last candle has climactic volume.
    - Buy after 3+ red candles, with the last candle's volume > 2x average volume.
    - Sell on the first subsequent green candle.
    """
    @property
    def name(self) -> str:
        return "Volume Climax Reversal"

    @property
    def description(self) -> str:
        return (
            "This strategy looks for signs of a 'selling climax' - a period of panicked selling that often precedes a reversal. "
            "It's identified by a series of down-days culminating in a massive volume spike.\n"
            "*Best Market:* Any market, but it's particularly useful for identifying bottoms after panic-selling events."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.sma(close='Volume', length=20, append=True, col_name='Volume_SMA_20')
        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: 3 red candles + high volume on the last one
        buy_cond = (self.df['Close'] < self.df['Open']) & \
                   (self.df['Close'].shift(1) < self.df['Open'].shift(1)) & \
                   (self.df['Close'].shift(2) < self.df['Open'].shift(2)) & \
                   (self.df['Volume'] > 2 * self.df['Volume_SMA_20'])

        # Sell condition: The first green candle appears (a sign the bounce has started)
        sell_cond = (self.df['Close'] > self.df['Open'])

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class FallingKnifeStochasticCatchStrategy(BaseStrategy):
    """
    Attempts to 'catch a falling knife' by buying on an extreme downward candle when Stochastics are deeply oversold.
    - Buy on a red candle with body > 3x ATR and Stochastic %K < 10.
    - Sell when Stochastic %K crosses back above %D.
    """
    @property
    def name(self) -> str:
        return "Falling Knife Stochastic Catch"

    @property
    def description(self) -> str:
        return (
            "A high-risk, high-reward strategy that tries to buy at the point of maximum bearishness. It combines an extreme price drop (ATR) "
            "with a deeply oversold momentum indicator (Stochastic).\n"
            "*Best Market:* Volatile markets. This is an aggressive strategy for experienced traders."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.atr(length=14, append=True)
        self.df.ta.stoch(high='High', low='Low', close='Close', k=14, d=3, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: Huge red candle + deeply oversold stochastic
        buy_cond = (self.df['Open'] > self.df['Close']) & \
                   ((self.df['Open'] - self.df['Close']) > 3 * self.df['ATRr_14']) & \
                   (self.df['STOCHk_14_3_3'] < 10)

        # Sell condition: Stochastic momentum crossover indicates the bounce is underway
        sell_cond = (self.df['STOCHk_14_3_3'] > self.df['STOCHd_14_3_3']) & \
                    (self.df['STOCHk_14_3_3'].shift(1) <= self.df['STOCHd_14_3_3'].shift(1))

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class RateOfChangeDipBuyStrategy(BaseStrategy):
    """
    Buys when the Rate of Change (ROC) indicates a sharp, short-term drop.
    - Buy when 3-period ROC is less than -5% and the candle is red.
    - Sell when 3-period ROC turns positive.
    """
    @property
    def name(self) -> str:
        return "Rate of Change Dip Buy"

    @property
    def description(self) -> str:
        return (
            "This strategy uses the Rate of Change (ROC) indicator to quantify the speed of a price drop. It buys when the price has fallen "
            "very quickly over a short period, anticipating a snap-back.\n"
            "*Best Market:* Markets that exhibit sharp but short-lived drops."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.roc(length=3, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: Sharp, fast drop confirmed by ROC
        buy_cond = (self.df['ROC_3'] < -5) & (self.df['Close'] < self.df['Open'])

        # Sell condition: Momentum turns positive again
        sell_cond = (self.df['ROC_3'] > 0)

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

# --- END: 5 NEW BEAR/RED CANDLE STRATEGIES ---


class VwapEmaScalpStrategy(BaseStrategy):
    """
    A professional scalping strategy using VWAP as a dynamic support/resistance level,
    confirmed by a fast/slow EMA crossover for trend direction.
    - Buy when price crosses above VWAP and the fast EMA (9) is above the slow EMA (21).
    - Sell when price crosses below VWAP and the fast EMA (9) is below the slow EMA (21).
    """
    @property
    def name(self) -> str:
        return "Pro Scalp (VWAP + Dual EMA)"

    @property
    def description(self) -> str:
        return (
            "This strategy is a staple for intraday futures scalping. It uses VWAP to identify the 'true' price, and a dual EMA system to confirm short-term momentum. "
            "It aims to enter trades as price moves away from the VWAP in the direction of the immediate trend.\n"
            "*Best Market:* High-volume, trending intraday markets. Ideal for the first few hours of a trading session."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.vwap(high='High', low='Low', close='Close', volume='Volume', append=True)
        self.df.ta.ema(close='Close', length=9, append=True)
        self.df.ta.ema(close='Close', length=21, append=True)
        
        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: Price breaks VWAP upwards with bullish momentum
        buy_cond = (self.df['Close'] > self.df['VWAP_D']) & \
                   (self.df['Close'].shift(1) <= self.df['VWAP_D'].shift(1)) & \
                   (self.df['EMA_9'] > self.df['EMA_21'])

        # Sell condition: Price breaks VWAP downwards with bearish momentum
        sell_cond = (self.df['Close'] < self.df['VWAP_D']) & \
                    (self.df['Close'].shift(1) >= self.df['VWAP_D'].shift(1)) & \
                    (self.df['EMA_9'] < self.df['EMA_21'])

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class BollingerBandSqueezeBreakoutStrategy(BaseStrategy):
    """
    Identifies periods of low volatility (a 'squeeze') and trades the subsequent breakout.
    - A squeeze is identified when Bollinger Band Width is at a multi-period low.
    - Buy when price breaks above the upper Bollinger Band after a squeeze.
    - Sell when price breaks below the lower Bollinger Band after a squeeze.
    """
    @property
    def name(self) -> str:
        return "Pro Scalp (BB Squeeze Breakout)"

    @property
    def description(self) -> str:
        return (
            "This strategy is based on the principle that periods of low volatility are followed by periods of high volatility. "
            "It finds a 'squeeze' and anticipates a powerful breakout, a common pattern in futures markets.\n"
            "*Best Market:* Any market, but particularly effective before major news events or session opens when volatility contracts before expanding."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.bbands(length=20, std=2, append=True)
        self.df['BB_WIDTH'] = self.df['BBU_20_2.0'] - self.df['BBL_20_2.0']
        self.df['SQUEEZE_ON'] = self.df['BB_WIDTH'] < self.df['BB_WIDTH'].rolling(120).min()

        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: Breakout upwards from a squeeze
        buy_cond = (self.df['SQUEEZE_ON'].shift(1)) & \
                   (self.df['Close'] > self.df['BBU_20_2.0']) & \
                   (self.df['Close'].shift(1) <= self.df['BBU_20_2.0'].shift(1))

        # Sell condition: Breakdown downwards from a squeeze
        sell_cond = (self.df['SQUEEZE_ON'].shift(1)) & \
                    (self.df['Close'] < self.df['BBL_20_2.0']) & \
                    (self.df['Close'].shift(1) >= self.df['BBL_20_2.0'].shift(1))

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class RsiTrendFilterScalpStrategy(BaseStrategy):
    """
    Uses RSI for entry signals but only in the direction of the larger trend.
    - Buy on an RSI oversold signal (< 30) only if the price is above the 200 EMA.
    - Sell on an RSI overbought signal (> 70) only if the price is below the 200 EMA.
    """
    @property
    def name(self) -> str:
        return "Pro Scalp (RSI with Trend Filter)"

    @property
    def description(self) -> str:
        return (
            "A classic scalping technique refined for consistency. It avoids counter-trend trading by using a long-term EMA as a 'permission slip' to trade. "
            "This filters out many false signals, aiming for higher probability entries.\n"
            "*Best Market:* Trending markets where pullbacks offer opportunities to join the dominant trend."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.rsi(length=14, append=True)
        self.df.ta.ema(length=200, append=True)
        
        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: Oversold pullback in a long-term uptrend
        buy_cond = (self.df['RSI_14'] < 30) & (self.df['Close'] > self.df['EMA_200'])

        # Sell condition: Overbought rally in a long-term downtrend
        sell_cond = (self.df['RSI_14'] > 70) & (self.df['Close'] < self.df['EMA_200'])

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class HeikinAshiMacdScalpStrategy(BaseStrategy):
    """
    Combines the smoothed trend visualization of Heikin Ashi candles with MACD for precise entries.
    - Buy on a MACD bullish crossover, but only when the Heikin Ashi candle is green.
    - Sell on a MACD bearish crossover, but only when the Heikin Ashi candle is red.
    """
    @property
    def name(self) -> str:
        return "Pro Scalp (Heikin Ashi + MACD)"

    @property
    def description(self) -> str:
        return (
            "This strategy uses Heikin Ashi candles to filter out market noise and identify the true trend. MACD crossovers are then used as entry triggers, "
            "ensuring the trade aligns with the smoothed momentum. This reduces whipsaws common in standard candlestick charts.\n"
            "*Best Market:* Markets with clear, developing trends on lower timeframes."
        )

    def generate_signals(self) -> pd.Series:
        ha_df = self.df.ta.ha(open='Open', high='High', low='Low', close='Close')
        self.df['HA_Close'] = ha_df['HA_close']
        self.df['HA_Open'] = ha_df['HA_open']
        
        self.df.ta.macd(close='HA_Close', fast=12, slow=26, signal=9, append=True)
        
        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: MACD bullish cross during a green Heikin Ashi trend
        buy_cond = (self.df['HA_Close'] > self.df['HA_Open']) & \
                   (self.df['MACD_12_26_9'] > self.df['MACDs_12_26_9']) & \
                   (self.df['MACD_12_26_9'].shift(1) <= self.df['MACDs_12_26_9'].shift(1))

        # Sell condition: MACD bearish cross during a red Heikin Ashi trend
        sell_cond = (self.df['HA_Close'] < self.df['HA_Open']) & \
                    (self.df['MACD_12_26_9'] < self.df['MACDs_12_26_9']) & \
                    (self.df['MACD_12_26_9'].shift(1) >= self.df['MACDs_12_26_9'].shift(1))

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class SmiScalpStrategy(BaseStrategy):
    """
    Uses the Stochastic Momentum Index (SMI), a more sensitive version of the standard Stochastic.
    - Buy when SMI crosses above its signal line from an oversold area (e.g., < -40).
    - Sell when SMI crosses below its signal line from an overbought area (e.g., > 40).
    """
    @property
    def name(self) -> str:
        return "Pro Scalp (SMI Momentum)"

    @property
    def description(self) -> str:
        return (
            "The Stochastic Momentum Index (SMI) is an improvement on the standard Stochastic oscillator, providing clearer signals and fewer whipsaws. "
            "This strategy aims to catch momentum shifts from extreme levels, ideal for quick scalps.\n"
            "*Best Market:* Ranging or moderately trending markets where momentum oscillates clearly."
        )

    def generate_signals(self) -> pd.Series:
        smi = self.df.ta.smi(close='Close', fast=5, slow=20, signal=5)
        self.df = pd.concat([self.df, smi], axis=1)
        
        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: Bullish SMI cross in oversold territory
        buy_cond = (self.df['SMI_5_20_5'] > self.df['SMIs_5_20_5']) & \
                   (self.df['SMI_5_20_5'].shift(1) <= self.df['SMIs_5_20_5'].shift(1)) & \
                   (self.df['SMI_5_20_5'] < -40)

        # Sell condition: Bearish SMI cross in overbought territory
        sell_cond = (self.df['SMI_5_20_5'] < self.df['SMIs_5_20_5']) & \
                    (self.df['SMI_5_20_5'].shift(1) >= self.df['SMIs_5_20_5'].shift(1)) & \
                    (self.df['SMI_5_20_5'] > 40)

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class ObvBreakoutScalpStrategy(BaseStrategy):
    """
    Trades price breakouts that are confirmed by breakouts in On-Balance Volume (OBV).
    - Buy when price breaks above a short-term high, and OBV also breaks a recent high.
    - Sell when price breaks below a short-term low, and OBV also breaks a recent low.
    """
    @property
    def name(self) -> str:
        return "Pro Scalp (OBV Confirmation)"

    @property
    def description(self) -> str:
        return (
            "This strategy validates price breakouts with volume flow. A breakout on price alone can be a fakeout, but a breakout confirmed by a surge in volume (indicated by OBV) "
            "suggests strong conviction behind the move, leading to higher probability trades.\n"
            "*Best Market:* Markets where volume is a key indicator of future price movement, such as major index futures."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.obv(close='Close', volume='Volume', append=True)
        self.df['PRICE_HIGH'] = self.df['High'].rolling(20).max()
        self.df['PRICE_LOW'] = self.df['Low'].rolling(20).min()
        self.df['OBV_HIGH'] = self.df['OBV'].rolling(20).max()
        self.df['OBV_LOW'] = self.df['OBV'].rolling(20).min()

        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: Price breakout confirmed by OBV breakout
        buy_cond = (self.df['Close'] > self.df['PRICE_HIGH'].shift(1)) & \
                   (self.df['OBV'] > self.df['OBV_HIGH'].shift(1))

        # Sell condition: Price breakdown confirmed by OBV breakdown
        sell_cond = (self.df['Close'] < self.df['PRICE_LOW'].shift(1)) & \
                    (self.df['OBV'] < self.df['OBV_LOW'].shift(1))

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class PivotPointReversalScalpStrategy(BaseStrategy):
    """
    Trades reversals at key daily pivot point levels.
    - Buy on a bullish reversal pattern (e.g., hammer, bullish engulfing) at a support pivot (S1, S2).
    - Sell on a bearish reversal pattern (e.g., shooting star, bearish engulfing) at a resistance pivot (R1, R2).
    """
    @property
    def name(self) -> str:
        return "Pro Scalp (Pivot Point Reversal)"

    @property
    def description(self) -> str:
        return (
            "Futures markets often respect pivot points as key intraday levels. This strategy waits for price to test a calculated support or resistance pivot "
            "and then looks for a classic candlestick reversal pattern to enter a high-probability scalp.\n"
            "*Best Market:* Any market with clear daily ranges and respect for technical levels."
        )

    def generate_signals(self) -> pd.Series:
        # Note: pandas-ta pivot calculation is basic. For pro use, daily pivots are constant for the day.
        # This implementation recalculates per bar, acting as a dynamic pivot.
        self.df.ta.pivot_points(high='High', low='Low', close='Close', append=True)
        
        signals = pd.Series(0, index=self.df.index).copy()

        # Simple reversal logic: price touches support and closes higher
        buy_cond = (self.df['Low'] <= self.df['S1_D']) & (self.df['Close'] > self.df['Open'])

        # Simple reversal logic: price touches resistance and closes lower
        sell_cond = (self.df['High'] >= self.df['R1_D']) & (self.df['Close'] < self.df['Open'])

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class KeltnerAdxScalpStrategy(BaseStrategy):
    """
    Trades breakouts of Keltner Channels, filtered by the ADX for trend strength.
    - Buy on a close above the upper Keltner Channel, but only if ADX is > 25 (strong trend).
    - Sell on a close below the lower Keltner Channel, but only if ADX is > 25 (strong trend).
    """
    @property
    def name(self) -> str:
        return "Pro Scalp (Keltner + ADX Filter)"

    @property
    def description(self) -> str:
        return (
            "This strategy combines a volatility-based entry (Keltner Channel breakout) with a trend strength filter (ADX). "
            "It aims to capture strong, impulsive moves and avoid fakeouts that occur in choppy, non-trending markets.\n"
            "*Best Market:* Volatile, trending markets where momentum is strong."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.kc(high='High', low='Low', close='Close', length=20, scalar=2, append=True)
        self.df.ta.adx(high='High', low='Low', close='Close', length=14, append=True)
        
        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: Breakout during a strong trend
        buy_cond = (self.df['Close'] > self.df['KCUe_20_2']) & (self.df['ADX_14'] > 25)

        # Sell condition: Breakdown during a strong trend
        sell_cond = (self.df['Close'] < self.df['KCLe_20_2']) & (self.df['ADX_14'] > 25)

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class ChoppinessFilteredScalpStrategy(BaseStrategy):
    """
    Uses the Choppiness Index to avoid trading in sideways markets.
    - If market is trending (Choppiness Index < 38.2), use a fast EMA crossover for signals.
    - If market is choppy (Choppiness Index > 61.8), do not trade.
    """
    @property
    def name(self) -> str:
        return "Pro Scalp (Choppiness Filter)"

    @property
    def description(self) -> str:
        return (
            "A major challenge in scalping is avoiding choppy 'meat grinder' markets. This strategy uses the Choppiness Index to identify a clear trend. "
            "Only when the market is trending does it deploy a simple EMA crossover system to enter trades.\n"
            "*Best Market:* It's designed to self-select, performing best in trending markets and staying flat in choppy ones."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.chop(high='High', low='Low', close='Close', length=14, append=True)
        self.df.ta.ema(close='Close', length=8, append=True)
        self.df.ta.ema(close='Close', length=13, append=True)
        
        signals = pd.Series(0, index=self.df.index).copy()
        
        is_trending = self.df['CHOP_14_1'] < 38.2

        # Buy condition: Bullish EMA cross in a trending market
        buy_cond = is_trending & \
                   (self.df['EMA_8'] > self.df['EMA_13']) & \
                   (self.df['EMA_8'].shift(1) <= self.df['EMA_13'].shift(1))

        # Sell condition: Bearish EMA cross in a trending market
        sell_cond = is_trending & \
                    (self.df['EMA_8'] < self.df['EMA_13']) & \
                    (self.df['EMA_8'].shift(1) >= self.df['EMA_13'].shift(1))

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class LaguerreRsiScalpStrategy(BaseStrategy):
    """
    Uses the Laguerre RSI, a modern, low-lag oscillator for fast signal generation.
    - Buy when the Laguerre RSI crosses above 0.2.
    - Sell when the Laguerre RSI crosses below 0.8.
    """
    @property
    def name(self) -> str:
        return "Pro Scalp (Laguerre RSI)"

    @property
    def description(self) -> str:
        return (
            "The Laguerre RSI is an advanced oscillator designed by John Ehlers that uses a digital signal processing filter to minimize lag. "
            "This makes it extremely responsive for scalping, providing timely entry and exit signals.\n"
            "*Best Market:* Fast-moving markets where quick reaction time is critical."
        )

    def generate_signals(self) -> pd.Series:
        # pandas-ta doesn't have Laguerre RSI directly, so we'll use a standard RSI with very short length as a proxy
        # For a true implementation, the Laguerre filter math would be needed.
        self.df.ta.rsi(close='Close', length=4, append=True)
        
        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: Crosses up from oversold
        buy_cond = (self.df['RSI_4'] > 20) & (self.df['RSI_4'].shift(1) <= 20)

        # Sell condition: Crosses down from overbought
        sell_cond = (self.df['RSI_4'] < 80) & (self.df['RSI_4'].shift(1) >= 80)

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

# --- END: 10 NEW PROFESSIONAL SCALPING STRATEGIES ---
# --- START: 10 NEW SCALPING STRATEGIES ---

class DualEMAVolumeScalpStrategy(BaseStrategy):
    """
    Dual EMA Crossover with Volume Filter: Fast EMA crossover confirmed by above-average volume.
    - Buy when short EMA crosses above long EMA and volume is above its SMA.
    - Sell when short EMA crosses below long EMA and volume is above its SMA.
    """
    @property
    def name(self) -> str:
        return "Dual EMA Volume Scalp"

    @property
    def description(self) -> str:
        return (
            "This scalping strategy uses a fast EMA crossover for entry, filtering signals with volume confirmation. "
            "It aims to capture quick moves when momentum is strong and supported by high trading activity.\n"
            "*Best Market:* Highly liquid futures markets on very low timeframes (e.g., 1m, 3m, 5m). Requires tight risk management."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.ema(close='Close', length=8, append=True)
        self.df.ta.ema(close='Close', length=21, append=True)
        self.df.ta.sma(close='Volume', length=20, append=True, col_name='Volume_SMA_20')
        
        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: Fast EMA crosses above slow EMA, and volume is high
        buy_cond = (self.df['EMA_8'] > self.df['EMA_21']) & \
                   (self.df['EMA_8'].shift(1) <= self.df['EMA_21'].shift(1)) & \
                   (self.df['Volume'] > self.df['Volume_SMA_20'])
        
        # Sell condition: Fast EMA crosses below slow EMA, and volume is high
        sell_cond = (self.df['EMA_8'] < self.df['EMA_21']) & \
                    (self.df['EMA_8'].shift(1) >= self.df['EMA_21'].shift(1)) & \
                    (self.df['Volume'] > self.df['Volume_SMA_20'])

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class RSIPullbackScalpStrategy(BaseStrategy):
    """
    RSI Pullback Scalp: Buys/sells on RSI pullback to a neutral zone within a trend.
    - Buy: Price in uptrend (above EMA), RSI pulls back to 40-50 and turns up.
    - Sell: Price in downtrend (below EMA), RSI pulls back to 50-60 and turns down.
    """
    @property
    def name(self) -> str:
        return "RSI Pullback Scalp"

    @property
    def description(self) -> str:
        return (
            "This strategy aims to enter trades during brief pullbacks within an established short-term trend, "
            "using RSI to identify temporary oversold/overbought conditions.\n"
            "*Best Market:* Clear, sustained intraday trends in futures markets. Avoid choppy conditions."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.rsi(close='Close', length=9, append=True)
        self.df.ta.ema(close='Close', length=20, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: Price above EMA, RSI pulls back to 40-50 and turns up
        buy_cond = (self.df['Close'] > self.df['EMA_20']) & \
                   (self.df['RSI_9'] > self.df['RSI_9'].shift(1)) & \
                   (self.df['RSI_9'].shift(1) >= 40) & (self.df['RSI_9'].shift(1) <= 50)
        
        # Sell condition: Price below EMA, RSI pulls back to 50-60 and turns down
        sell_cond = (self.df['Close'] < self.df['EMA_20']) & \
                    (self.df['RSI_9'] < self.df['RSI_9'].shift(1)) & \
                    (self.df['RSI_9'].shift(1) >= 50) & (self.df['RSI_9'].shift(1) <= 60)

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class VWAPBandsScalpStrategy(BaseStrategy):
    """
    VWAP Bands Scalp: Trades mean reversion or breakouts from VWAP standard deviation bands.
    - Buy when price touches lower VWAP band and reverses up.
    - Sell when price touches upper VWAP band and reverses down.
    """
    @property
    def name(self) -> str:
        return "VWAP Bands Scalp"

    @property
    def description(self) -> str:
        return (
            "This strategy uses Volume Weighted Average Price (VWAP) and its standard deviation bands to identify "
            "overextensions from the average traded price. It can be used for mean reversion or breakout plays.\n"
            "*Best Market:* Intraday futures trading, especially for identifying institutional liquidity zones."
        )

    def generate_signals(self) -> pd.Series:
        # VWAP with 1 and 2 standard deviation bands
        vwap_bands = self.df.ta.vwap(high='High', low='Low', close='Close', volume='Volume', append=True)
        
        # Assuming pandas_ta adds columns like 'VWAP_D', 'VWAP_D_LB', 'VWAP_D_UB' for lower/upper bands
        # We need to ensure these columns exist or calculate them manually if not.
        # For simplicity, let's use the default VWAP and manually calculate bands if pandas_ta doesn't provide them directly
        # For pandas_ta, VWAP itself is usually just 'VWAP'. Bands might need custom calculation or specific `std` parameter.
        # Let's assume a standard implementation of VWAP bands (mean +/- std dev of price from VWAP)
        
        # Recalculate VWAP and add custom bands for clarity if pandas_ta doesn't provide them by default.
        # For this example, let's assume `pandas_ta.vwap` gives us `VWAP` and we'll compute simple bands.
        # Note: pandas_ta's VWAP doesn't directly give bands. We'll use a simplified approach for demonstration.
        # A more robust solution would involve calculating intraday standard deviation from VWAP.
        
        # For now, let's use the standard VWAP and assume we're looking for extreme deviations.
        self.df.ta.vwap(high='High', low='Low', close='Close', volume='Volume', append=True)
        
        # Simplified band logic: Price significantly deviates from VWAP
        # This is a placeholder; real VWAP bands are more complex.
        self.df['VWAP_Upper_Band'] = self.df['VWAP_D'] + (self.df['Close'].rolling(window=20).std() * 1.5)
        self.df['VWAP_Lower_Band'] = self.df['VWAP_D'] - (self.df['Close'].rolling(window=20).std() * 1.5)

        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: Price touches lower band and reverses up
        buy_cond = (self.df['Close'] < self.df['VWAP_Lower_Band']) & \
                   (self.df['Close'] > self.df['Close'].shift(1))
        
        # Sell condition: Price touches upper band and reverses down
        sell_cond = (self.df['Close'] > self.df['VWAP_Upper_Band']) & \
                    (self.df['Close'] < self.df['Close'].shift(1))

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class ATRTrailingStopScalpStrategy(BaseStrategy):
    """
    ATR Trailing Stop Scalp: Uses ATR for dynamic stop-loss and profit-taking targets.
    - Buy when price breaks above a short-term high, with initial stop at 1.5x ATR below.
    - Sell when price breaks below a short-term low, with initial stop at 1.5x ATR above.
    (Signals here are for entry, exit logic would be handled by a trading system using ATR).
    """
    @property
    def name(self) -> str:
        return "ATR Trailing Stop Scalp"

    @property
    def description(self) -> str:
        return (
            "This strategy focuses on dynamic risk management using Average True Range (ATR). "
            "Entries are based on short-term breakouts, with ATR defining volatility-adjusted stop-loss and take-profit levels.\n"
            "*Best Market:* Volatile futures markets where price moves quickly. Requires robust execution and management of trailing stops."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.atr(length=10, append=True)
        
        signals = pd.Series(0, index=self.df.index).copy()

        # Simple breakout entry for demonstration
        # Buy: Price breaks above previous high by a small margin (e.g., 0.5 * ATR)
        buy_cond = (self.df['Close'] > self.df['High'].shift(1) + (0.5 * self.df['ATRr_10']))
        
        # Sell: Price breaks below previous low by a small margin
        sell_cond = (self.df['Close'] < self.df['Low'].shift(1) - (0.5 * self.df['ATRr_10']))

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class MomentumDivergenceScalpStrategy(BaseStrategy):
    """
    Momentum Divergence Scalp: Short-term price momentum vs. oscillator divergence.
    - Bullish Divergence: Price makes lower low, but short-term RSI makes higher low (Buy).
    - Bearish Divergence: Price makes higher high, but short-term RSI makes lower high (Sell).
    """
    @property
    def name(self) -> str:
        return "Momentum Divergence Scalp"

    @property
    def description(self) -> str:
        return (
            "This strategy identifies subtle shifts in market momentum by detecting divergences between price action "
            "and a fast momentum oscillator like RSI. It aims to catch reversals early for quick profits.\n"
            "*Best Market:* Any market, but particularly effective in ranging or choppy conditions where trend-following struggles."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.rsi(close='Close', length=5, append=True) # Very fast RSI
        signals = pd.Series(0, index=self.df.index).copy()

        if len(self.df) < 3:
            return signals

        # Bullish Divergence (simplified): Price lower low, RSI higher low
        buy_cond = (self.df['Low'] < self.df['Low'].shift(1)) & \
                   (self.df['RSI_5'] > self.df['RSI_5'].shift(1)) & \
                   (self.df['RSI_5'] < 30) # Only consider oversold divergences
        
        # Bearish Divergence (simplified): Price higher high, RSI lower high
        sell_cond = (self.df['High'] > self.df['High'].shift(1)) & \
                    (self.df['RSI_5'] < self.df['RSI_5'].shift(1)) & \
                    (self.df['RSI_5'] > 70) # Only consider overbought divergences

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class PivotPointReversalScalpStrategy(BaseStrategy):
    """
    Pivot Point Reversal Scalp: Trades bounces/breaks around daily pivot points.
    - Buy on bounce from S1/S2 with bullish candle.
    - Sell on bounce from R1/R2 with bearish candle.
    (Note: Daily pivots require daily OHLC or pre-calculated values; here, we'll simulate with a simple price level logic).
    """
    @property
    def name(self) -> str:
        return "Pivot Point Reversal Scalp"

    @property
    def description(self) -> str:
        return (
            "This strategy leverages the concept of daily pivot points, which are significant support and resistance levels "
            "derived from the previous day's trading range. It aims to scalp bounces or breaks around these key levels.\n"
            "*Best Market:* Intraday futures trading, especially for highly liquid instruments where pivot points are widely followed."
        )

    def generate_signals(self) -> pd.Series:
        # This strategy typically requires daily High, Low, Close to calculate pivots.
        # For a live intraday scenario, pivots would be calculated once at the start of the day.
        # Since pandas_ta doesn't have a direct 'pivot points' function that dynamically adjusts,
        # we'll create a simplified mock for demonstration.
        # In a real system, you'd calculate these once per day.
        
        # Mocking a simple "support" and "resistance" for illustration
        # In practice, you'd use actual pivot point formulas (e.g., Classic, Woodie, Camarilla)
        # based on the previous day's OHLC.
        
        # Let's use a very short EMA as a proxy for "local support/resistance" for scalping
        self.df.ta.ema(close='Close', length=10, append=True)
        self.df.ta.ema(close='Close', length=30, append=True) # A slightly slower EMA as a 'pivot' proxy
        
        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: Price drops to a "support" (slower EMA) and bounces with a bullish candle
        buy_cond = (self.df['Close'] > self.df['EMA_30']) & \
                   (self.df['Close'].shift(1) <= self.df['EMA_30'].shift(1)) & \
                   (self.df['Close'] > self.df['Open']) # Bullish candle
        
        # Sell condition: Price rises to a "resistance" (slower EMA) and reverses with a bearish candle
        sell_cond = (self.df['Close'] < self.df['EMA_30']) & \
                    (self.df['Close'].shift(1) >= self.df['EMA_30'].shift(1)) & \
                    (self.df['Close'] < self.df['Open']) # Bearish candle

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class TickVolumeBreakoutScalpStrategy(BaseStrategy):
    """
    Tick Volume Breakout Scalp: Identifies breakouts on unusually high tick volume.
    - Buy on price breakout (new high) with volume significantly above average.
    - Sell on price breakdown (new low) with volume significantly above average.
    (Assumes 'Volume' column represents tick volume or actual volume).
    """
    @property
    def name(self) -> str:
        return "Tick Volume Breakout Scalp"

    @property
    def description(self) -> str:
        return (
            "This strategy focuses on sudden surges in trading activity (volume) accompanying price breakouts. "
            "High volume confirms the strength of the breakout, making it a reliable signal for quick entries.\n"
            "*Best Market:* Fast-moving, highly liquid futures markets where volume data is readily available and indicative of institutional activity."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.sma(close='Volume', length=20, append=True, col_name='Volume_SMA_20')
        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: New high and volume surge
        buy_cond = (self.df['Close'] > self.df['High'].rolling(window=5).max().shift(1)) & \
                   (self.df['Volume'] > 1.5 * self.df['Volume_SMA_20'])
        
        # Sell condition: New low and volume surge
        sell_cond = (self.df['Close'] < self.df['Low'].rolling(window=5).min().shift(1)) & \
                    (self.df['Volume'] > 1.5 * self.df['Volume_SMA_20'])

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class RenkoBarReversalScalpStrategy(BaseStrategy):
    """
    Renko Bar Reversal Scalp: Uses Renko bricks for cleaner trend signals, trading reversals.
    - Buy when Renko bar flips from red to green.
    - Sell when Renko bar flips from green to red.
    (Note: Requires Renko bar data, which is not directly from OHLC. Simulating with price action for now).
    """
    @property
    def name(self) -> str:
        return "Renko Bar Reversal Scalp"

    @property
    def description(self) -> str:
        return (
            "Renko charts filter out time and minor price movements, focusing purely on price changes of a defined size (brick size). "
            "This strategy aims to capture cleaner trend reversals by trading Renko brick color changes.\n"
            "*Best Market:* Trending markets, as Renko charts excel at highlighting sustained moves and reducing noise. "
            "Requires a good understanding of optimal brick size for the instrument."
        )

    def generate_signals(self) -> pd.Series:
        # pandas_ta does not directly generate Renko bars.
        # We will simulate Renko-like behavior by detecting significant price reversals.
        # A more accurate implementation would involve converting OHLC to Renko.

        signals = pd.Series(0, index=self.df.index).copy()

        # Simplified Renko-like reversal:
        # Buy: Current close is significantly higher than a recent low, indicating a "green brick" formation
        # after a "red brick" period.
        buy_cond = (self.df['Close'] > self.df['Low'].rolling(window=3).min().shift(1) * 1.005) & \
                   (self.df['Close'] > self.df['Open']) # Current candle is green
        
        # Sell: Current close is significantly lower than a recent high, indicating a "red brick" formation
        # after a "green brick" period.
        sell_cond = (self.df['Close'] < self.df['High'].rolling(window=3).max().shift(1) * 0.995) & \
                    (self.df['Close'] < self.df['Open']) # Current candle is red

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class MarketProfilePOCRejectionScalpStrategy(BaseStrategy):
    """
    Market Profile POC Rejection Scalp: Trades rejection from Point of Control (POC) or Value Area.
    - Buy when price tests POC/Value Area Low and bounces.
    - Sell when price tests POC/Value Area High and rejects.
    (Note: Requires Market Profile data, which is not standard OHLC. Simulating with volume-weighted price levels).
    """
    @property
    def name(self) -> str:
        return "Market Profile POC Rejection Scalp"

    @property
    def description(self) -> str:
        return (
            "This strategy is based on Market Profile concepts, which analyze price distribution over time to identify "
            "areas of high liquidity and fair value (Point of Control - POC, Value Area). "
            "It aims to scalp reversals from these significant price levels.\n"
            "*Best Market:* Intraday futures trading, especially for instruments with well-defined trading ranges and clear volume profiles."
        )

    def generate_signals(self) -> pd.Series:
        # Market Profile requires more complex data than simple OHLC (e.g., TPO or detailed volume at price).
        # We will simulate a "volume-weighted average" as a proxy for POC for demonstration.
        # In a real scenario, you'd calculate daily/session POC and Value Areas.
        
        self.df['VWAP'] = self.df.ta.vwap(high='High', low='Low', close='Close', volume='Volume')
        
        # Simple proxy for "Value Area High/Low" based on VWAP and recent price range
        self.df['Proxy_VAH'] = self.df['VWAP'] + (self.df['High'].rolling(window=10).std() * 0.5)
        self.df['Proxy_VAL'] = self.df['VWAP'] - (self.df['Low'].rolling(window=10).std() * 0.5)
        
        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: Price touches Proxy_VAL and bounces with a bullish candle
        buy_cond = (self.df['Low'] <= self.df['Proxy_VAL']) & \
                   (self.df['Close'] > self.df['Open']) & \
                   (self.df['Close'] > self.df['Proxy_VAL']) # Closed above VAL after touching
        
        # Sell condition: Price touches Proxy_VAH and rejects with a bearish candle
        sell_cond = (self.df['High'] >= self.df['Proxy_VAH']) & \
                    (self.df['Close'] < self.df['Open']) & \
                    (self.df['Close'] < self.df['Proxy_VAH']) # Closed below VAH after touching

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class OrderFlowImbalanceScalpStrategy(BaseStrategy):
    """
    Order Flow Imbalance Scalp: Trades based on significant buying/selling pressure imbalances.
    - Buy on strong buying imbalance (e.g., large green candle with high volume at low).
    - Sell on strong selling imbalance (e.g., large red candle with high volume at high).
    (Note: True order flow requires Level 2 data. Simulating with price action and volume characteristics).
    """
    @property
    def name(self) -> str:
        return "Order Flow Imbalance Scalp"

    @property
    def description(self) -> str:
        return (
            "This strategy attempts to infer order flow imbalances from standard OHLCV data. "
            "It looks for aggressive buying or selling pressure that indicates a strong directional move is likely to continue or reverse.\n"
            "*Best Market:* Highly liquid futures markets with transparent volume data. This is a more advanced concept, and the implementation here is a simplification."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.sma(close='Volume', length=10, append=True, col_name='Volume_SMA_10')
        signals = pd.Series(0, index=self.df.index).copy()

        # Proxy for strong buying imbalance: Large green candle, high volume, closing near high
        buy_cond = (self.df['Close'] > self.df['Open']) & \
                   ((self.df['Close'] - self.df['Open']) > self.df['Close'].diff().abs().rolling(window=5).mean() * 1.5) & \
                   (self.df['Volume'] > 1.5 * self.df['Volume_SMA_10']) & \
                   (self.df['Close'] > self.df['High'].shift(1)) # New high confirms strength
        
        # Proxy for strong selling imbalance: Large red candle, high volume, closing near low
        sell_cond = (self.df['Close'] < self.df['Open']) & \
                    ((self.df['Open'] - self.df['Close']) > self.df['Close'].diff().abs().rolling(window=5).mean() * 1.5) & \
                    (self.df['Volume'] > 1.5 * self.df['Volume_SMA_10']) & \
                    (self.df['Close'] < self.df['Low'].shift(1)) # New low confirms weakness

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class CandlestickPatternScalpStrategy(BaseStrategy):
    """
    Candlestick Pattern Scalp: Trades common reversal/continuation patterns.
    - Buy on Bullish Engulfing, Hammer, or Morning Star.
    - Sell on Bearish Engulfing, Hanging Man, or Evening Star.
    (Note: pandas_ta has some pattern detection, but manual checks are often more robust for specific patterns).
    """
    @property
    def name(self) -> str:
        return "Candlestick Pattern Scalp"

    @property
    def description(self) -> str:
        return (
            "This strategy identifies high-probability reversal or continuation patterns directly from candlestick formations. "
            "It's a visual approach translated into code for quick entries and exits.\n"
            "*Best Market:* Any market, but patterns are often more reliable on higher liquidity and lower timeframes for scalping."
        )

    def generate_signals(self) -> pd.Series:
        signals = pd.Series(0, index=self.df.index).copy()

        # Simplified Bullish Engulfing (current candle engulfs previous red candle)
        # Requires at least 2 candles
        if len(self.df) > 1:
            bullish_engulfing = (self.df['Close'] > self.df['Open']) & \
                                (self.df['Open'].shift(1) > self.df['Close'].shift(1)) & \
                                (self.df['Close'] > self.df['Open'].shift(1)) & \
                                (self.df['Open'] < self.df['Close'].shift(1))
            signals[bullish_engulfing] = 1

            # Simplified Bearish Engulfing (current candle engulfs previous green candle)
            bearish_engulfing = (self.df['Close'] < self.df['Open']) & \
                                (self.df['Close'].shift(1) > self.df['Open'].shift(1)) & \
                                (self.df['Open'] > self.df['Close'].shift(1)) & \
                                (self.df['Close'] < self.df['Open'].shift(1))
            signals[bearish_engulfing] = -1
            
        return signals

class PriceActionBreakRetestScalpStrategy(BaseStrategy):
    """
    Price Action Break & Retest Scalp: Trades the retest of broken support/resistance.
    - Buy when price breaks resistance, then retests it as support and bounces.
    - Sell when price breaks support, then retests it as resistance and rejects.
    (Note: Requires identifying S/R levels, which can be dynamic. Simulating with EMA for dynamic S/R).
    """
    @property
    def name(self) -> str:
        return "Price Action Break & Retest Scalp"

    @property
    def description(self) -> str:
        return (
            "This classic price action strategy capitalizes on the tendency of broken support to become new resistance, and vice-versa. "
            "It waits for a retest of the broken level before entering, aiming for higher probability trades.\n"
            "*Best Market:* Any market, but particularly effective in trending markets where levels are clearly defined and respected."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.ema(close='Close', length=20, append=True) # Use EMA as dynamic S/R
        signals = pd.Series(0, index=self.df.index).copy()

        # Buy condition: Price breaks above EMA, then pulls back to EMA and bounces
        # (Simplified: EMA acts as dynamic resistance broken, then retested as support)
        buy_cond = (self.df['Close'] > self.df['EMA_20']) & \
                   (self.df['Close'].shift(1) < self.df['EMA_20'].shift(1)) & \
                   (self.df['Low'] <= self.df['EMA_20']) & \
                   (self.df['Close'] > self.df['Open']) # Current candle is bullish bounce
        
        # Sell condition: Price breaks below EMA, then pulls back to EMA and rejects
        # (Simplified: EMA acts as dynamic support broken, then retested as resistance)
        sell_cond = (self.df['Close'] < self.df['EMA_20']) & \
                    (self.df['Close'].shift(1) > self.df['EMA_20'].shift(1)) & \
                    (self.df['High'] >= self.df['EMA_20']) & \
                    (self.df['Close'] < self.df['Open']) # Current candle is bearish rejection

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

class FibonacciRetracementScalpStrategy(BaseStrategy):
    """
    Fibonacci Retracement Scalp: Trades bounces/breaks off key Fibonacci levels.
    - Buy on bounce from 0.5 or 0.618 Fib level in an uptrend.
    - Sell on rejection from 0.5 or 0.618 Fib level in a downtrend.
    (Note: Requires identifying swing high/low for Fib calculation. Simulating with a recent range).
    """
    @property
    def name(self) -> str:
        return "Fibonacci Retracement Scalp"

    @property
    def description(self) -> str:
        return (
            "This strategy uses Fibonacci retracement levels (e.g., 0.382, 0.5, 0.618) to identify potential support and resistance zones "
            "where price might reverse or consolidate during a trend. It aims to scalp bounces off these levels.\n"
            "*Best Market:* Trending markets, as Fibonacci levels are most effective in defining pullbacks within a larger move."
        )

    def generate_signals(self) -> pd.Series:
        signals = pd.Series(0, index=self.df.index).copy()

        # To implement Fibonacci, you need to define a swing high and a swing low.
        # This is complex to automate perfectly without lookback periods and pattern recognition.
        # For demonstration, let's use a simplified approach based on recent min/max.
        
        # Calculate a recent high and low to define a "swing"
        recent_high = self.df['High'].rolling(window=10).max()
        recent_low = self.df['Low'].rolling(window=10).min()
        
        # Calculate the range
        price_range = recent_high - recent_low
        
        # Define Fib levels (simplified for illustration)
        fib_50 = recent_high - (price_range * 0.50)
        fib_618 = recent_high - (price_range * 0.618)

        # Buy condition: Price pulls back to 0.50 or 0.618 Fib and bounces (bullish candle)
        buy_cond = ((self.df['Low'] <= fib_50) | (self.df['Low'] <= fib_618)) & \
                   (self.df['Close'] > self.df['Open']) & \
                   (self.df['Close'] > self.df['Close'].shift(1)) # Confirming bounce
        
        # Sell condition: Price rallies to 0.50 or 0.618 Fib and rejects (bearish candle)
        # (Reverse Fib for downtrend or consider rejection from these levels in an uptrend)
        # For simplicity, let's just reverse the buy logic for sell.
        fib_50_sell = recent_low + (price_range * 0.50)
        fib_618_sell = recent_low + (price_range * 0.618)

        sell_cond = ((self.df['High'] >= fib_50_sell) | (self.df['High'] >= fib_618_sell)) & \
                    (self.df['Close'] < self.df['Open']) & \
                    (self.df['Close'] < self.df['Close'].shift(1)) # Confirming rejection

        signals[buy_cond] = 1
        signals[sell_cond] = -1
        
        return signals

# --- END: 10 NEW SCALPING STRATEGIES ---

# --- START: 10 NEW STRATEGIES FOR DOMINANT BULL ON SUPPORT (15M Timeframe) ---

class SupportBounceEngulfingStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "Support Bounce with Bullish Engulfing"
    
    @property
    def description(self) -> str:
        return ("This strategy identifies a key support level (using a 100-period EMA) and enters on a strong bullish engulfing candle, signaling a powerful reversal.\n"
                "*Best Market:* Trending markets. Excellent for buying pullbacks to a dynamic support level in a clear uptrend.")

    def generate_signals(self) -> pd.Series:
        self.df.ta.ema(length=100, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        is_bullish_engulfing = (self.df['Close'] > self.df['Open']) & \
                               (self.df['Close'].shift(1) < self.df['Open'].shift(1)) & \
                               (self.df['Close'] > self.df['Open'].shift(1)) & \
                               (self.df['Open'] < self.df['Close'].shift(1))
        is_at_support = abs(self.df['Close'] - self.df['EMA_100']) / self.df['EMA_100'] < 0.01

        buy_cond = is_at_support & is_bullish_engulfing
        signals[buy_cond] = 1
        signals[buy_cond.shift(5).fillna(False)] = -1
        return signals

class RsiOversoldMacdConfirmStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "RSI Oversold at Support with MACD Confirmation"
    
    @property
    def description(self) -> str:
        return ("A confluence strategy that buys when price is at a major support level (200 EMA), RSI is deeply oversold (<30), and MACD confirms bullish momentum with an upward cross.\n"
                "*Best Market:* Trending markets experiencing deep pullbacks. The combination of indicators aims to find the exhaustion point of a correction within a larger uptrend.")

    def generate_signals(self) -> pd.Series:
        self.df.ta.ema(length=200, append=True)
        self.df.ta.rsi(length=14, append=True)
        self.df.ta.macd(fast=12, slow=26, signal=9, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        is_at_support = abs(self.df['Close'] - self.df['EMA_200']) / self.df['EMA_200'] < 0.02
        is_rsi_oversold = self.df['RSI_14'] < 30
        is_macd_cross_up = (self.df['MACD_12_26_9'] > self.df['MACDs_12_26_9']) & \
                           (self.df['MACD_12_26_9'].shift(1) <= self.df['MACDs_12_26_9'].shift(1))

        buy_cond = is_at_support & is_rsi_oversold & is_macd_cross_up
        signals[buy_cond] = 1
        signals[(self.df['RSI_14'] > 70)] = -1
        return signals

class VwapReclaimStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "VWAP Reclaim on Support"
    
    @property
    def description(self) -> str:
        return ("An intraday strategy that uses the Volume-Weighted Average Price (VWAP) as dynamic support. It buys when the price dips below VWAP and then reclaims it with a strong bullish candle.\n"
                "*Best Market:* High-volume intraday markets (like stock index futures) where VWAP is a significant level for institutional traders. Best on days that open and establish a clear trend.")

    def generate_signals(self) -> pd.Series:
        self.df.ta.vwap(append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        price_crosses_above_vwap = (self.df['Close'] > self.df['VWAP_D']) & (self.df['Close'].shift(1) <= self.df['VWAP_D'].shift(1))
        is_bullish_candle = self.df['Close'] > self.df['Open']

        buy_cond = price_crosses_above_vwap & is_bullish_candle
        signals[buy_cond] = 1
        signals[(self.df['Close'] < self.df['VWAP_D']) & (self.df['Close'].shift(1) >= self.df['VWAP_D'].shift(1))] = -1
        return signals

class StochasticFibRetracementStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "Fibonacci Retracement with Stochastic Cross"

    @property
    def description(self) -> str:
        return ("In an uptrend, buys pullbacks to the 61.8% Fibonacci support level, with entry confirmed by a bullish Stochastic crossover in the oversold zone.\n"
                "*Best Market:* Clearly trending markets with predictable wave structures (impulse and correction). It aims to enter at the end of a corrective wave.")

    def generate_signals(self) -> pd.Series:
        self.df.ta.stoch(k=14, d=3, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        highest_high = self.df['High'].rolling(50).max()
        lowest_low = self.df['Low'].rolling(50).min()
        fib_level_618 = highest_high - 0.618 * (highest_high - lowest_low)

        is_at_fib_support = abs(self.df['Close'] - fib_level_618) / fib_level_618 < 0.01
        stoch_cross_up_oversold = (self.df['STOCHk_14_3_3'] > self.df['STOCHd_14_3_3']) & \
                                  (self.df['STOCHk_14_3_3'].shift(1) <= self.df['STOCHd_14_3_3'].shift(1)) & \
                                  (self.df['STOCHk_14_3_3'] < 20)

        buy_cond = is_at_fib_support & stoch_cross_up_oversold
        signals[buy_cond] = 1
        signals[(self.df['STOCHk_14_3_3'] < self.df['STOCHd_14_3_3']) & (self.df['STOCHk_14_3_3'].shift(1) >= self.df['STOCHd_14_3_3'].shift(1)) & (self.df['STOCHk_14_3_3'] > 80)] = -1
        return signals

class SupertrendFlipDemandZoneStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "Supertrend Flip at Demand Zone"

    @property
    def description(self) -> str:
        return ("Identifies a demand zone (proxied by a 50-period low) and waits for the Supertrend indicator to flip bullish, confirming a potential trend reversal from support.\n"
                "*Best Market:* Markets transitioning from a downtrend or consolidation into a new uptrend. It's designed to catch early trend reversals from significant price lows.")

    def generate_signals(self) -> pd.Series:
        self.df.ta.supertrend(length=10, multiplier=2, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        is_in_demand_zone = self.df['Close'] < self.df['Low'].rolling(50).min() * 1.02
        supertrend_flips_bullish = (self.df['SUPERTd_10_2.0'] == 1) & (self.df['SUPERTd_10_2.0'].shift(1) == -1)

        buy_cond = is_in_demand_zone & supertrend_flips_bullish
        signals[buy_cond] = 1
        signals[(self.df['SUPERTd_10_2.0'] == -1) & (self.df['SUPERTd_10_2.0'].shift(1) == 1)] = -1
        return signals

class CciDivergenceSupportStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "Bullish CCI Divergence at Support"

    @property
    def description(self) -> str:
        return ("Buys when the price makes a new low but the Commodity Channel Index (CCI) makes a higher low, indicating weakening bearish momentum at a support level (100 EMA).\n"
                "*Best Market:* Markets showing signs of trend exhaustion. Excellent for spotting potential reversals where downward momentum is fading at a key support area.")

    def generate_signals(self) -> pd.Series:
        self.df.ta.ema(length=100, append=True)
        self.df.ta.cci(length=20, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        is_at_support = abs(self.df['Close'] - self.df['EMA_100']) / self.df['EMA_100'] < 0.02
        bullish_divergence = (self.df['Low'] < self.df['Low'].shift(1)) & (self.df['CCI_20_0.015'] > self.df['CCI_20_0.015'].shift(1))

        buy_cond = is_at_support & bullish_divergence
        signals[buy_cond] = 1
        signals[(self.df['CCI_20_0.015'] > 100) & (self.df['CCI_20_0.015'].shift(1) <= 100)] = -1
        return signals

class KcLowerBandMfiStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "Keltner Channel Lower Band with MFI"

    @property
    def description(self) -> str:
        return ("A mean-reversion strategy that buys when price touches or breaks the lower Keltner Channel band, with confirmation from an oversold Money Flow Index (MFI < 20).\n"
                "*Best Market:* Ranging or choppy markets where prices tend to revert to the mean. MFI adds a volume-based confirmation to avoid catching a falling knife in a strong downtrend.")

    def generate_signals(self) -> pd.Series:
        self.df.ta.kc(length=20, scalar=2, append=True)
        self.df.ta.mfi(length=14, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        price_at_lower_kc = self.df['Close'] <= self.df['KCLe_20_2']
        mfi_oversold = self.df['MFI_14'] < 20

        buy_cond = price_at_lower_kc & mfi_oversold
        signals[buy_cond] = 1
        signals[self.df['Close'] >= self.df['KCUe_20_2']] = -1
        return signals

class IchimokuKumoSupportStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "Ichimoku Kumo Support Bounce"

    @property
    def description(self) -> str:
        return ("A comprehensive trend strategy that buys when price, in an uptrend, pulls back to the top of the Ichimoku Cloud (Kumo), which acts as a strong support area.\n"
                "*Best Market:* Strong, established trending markets where the price is consistently staying above the Ichimoku Cloud. This strategy buys structured pullbacks within that trend.")

    def generate_signals(self) -> pd.Series:
        ichimoku_df = self.df.ta.ichimoku(append=True)[0]
        self.df = self.df.join(ichimoku_df)
        signals = pd.Series(0, index=self.df.index).copy()

        price_above_cloud = (self.df['Close'] > self.df['ISA_9_26_52']) & (self.df['Close'] > self.df['ISB_26_52'])
        price_touches_kumo_top = (self.df['Low'] <= self.df['ISA_9_26_52']) & (self.df['Close'] > self.df['ISA_9_26_52'])
        
        buy_cond = price_above_cloud.shift(1) & price_touches_kumo_top
        signals[buy_cond] = 1
        signals[self.df['Close'] < self.df['IKS_26']] = -1
        return signals

class HullMaAdxSupportStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "Hull MA Support with ADX Confirmation"

    @property
    def description(self) -> str:
        return ("Uses the fast-reacting Hull Moving Average (HMA) as tight support. Buys bounces off a rising HMA, but only when ADX (>25) confirms a strong, established trend.\n"
                "*Best Market:* Strongly trending markets. The ADX filter is crucial, ensuring entries are only taken when the trend has significant momentum, avoiding choppy conditions.")

    def generate_signals(self) -> pd.Series:
        self.df.ta.hma(length=21, append=True)
        self.df.ta.adx(length=14, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        hma_is_rising = self.df['HMA_21'] > self.df['HMA_21'].shift(1)
        price_bounces_off_hma = (self.df['Low'] <= self.df['HMA_21']) & (self.df['Close'] > self.df['HMA_21'])
        trend_is_strong = self.df['ADX_14'] > 25

        buy_cond = hma_is_rising & price_bounces_off_hma & trend_is_strong
        signals[buy_cond] = 1
        signals[self.df['HMA_21'] <= self.df['HMA_21'].shift(1)] = -1
        return signals

class DoubleBottomVolumeStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "Double Bottom at Support with Volume Spike"
    
    @property
    def description(self) -> str:
        return ("Identifies a classic double bottom reversal pattern at a support zone (50 EMA), with a required volume spike on the second low to confirm capitulation and buyer interest.\n"
                "*Best Market:* Any market, but particularly effective at the end of a downtrend or a significant correction. It identifies a classic reversal pattern confirmed by seller exhaustion (volume spike).")

    def generate_signals(self) -> pd.Series:
        self.df.ta.ema(length=50, append=True)
        self.df.ta.sma(close='Volume', length=20, append=True, col_name='Volume_SMA_20')
        signals = pd.Series(0, index=self.df.index).copy()

        low_10 = self.df['Low'].rolling(10).min()
        is_new_low = self.df['Low'] <= low_10
        potential_second_low = (self.df['Low'].shift(1) > low_10.shift(2)) & \
                               (is_new_low) & \
                               (abs(self.df['Low'] - low_10.shift(2)) / low_10.shift(2) < 0.01)

        volume_spike = self.df['Volume'] > 1.5 * self.df['Volume_SMA_20']
        is_at_support = abs(self.df['Close'] - self.df['EMA_50']) / self.df['EMA_50'] < 0.02

        buy_cond = potential_second_low & volume_spike & is_at_support
        signals[buy_cond] = 1
        signals[buy_cond.shift(10).fillna(False)] = -1
        return signals

# --- END: 10 NEW BULLISH STRATEGIES ---


# --- START: 10 NEW STRATEGIES FOR DOMINANT SHORT ON RESISTANCE (15M Timeframe) ---

class ResistanceRejectionEngulfingStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "Resistance Rejection with Bearish Engulfing"
    
    @property
    def description(self) -> str:
        return ("This strategy identifies a key resistance level (100-period EMA) and enters a short position on a strong bearish engulfing candle, signaling a powerful reversal down.\n"
                "*Best Market:* Trending markets. Excellent for shorting rallies to a dynamic resistance level in a clear downtrend.")

    def generate_signals(self) -> pd.Series:
        self.df.ta.ema(length=100, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        is_bearish_engulfing = (self.df['Open'] > self.df['Close']) & \
                               (self.df['Open'].shift(1) < self.df['Close'].shift(1)) & \
                               (self.df['Open'] > self.df['Close'].shift(1)) & \
                               (self.df['Close'] < self.df['Open'].shift(1))
        is_at_resistance = abs(self.df['Close'] - self.df['EMA_100']) / self.df['EMA_100'] < 0.01

        sell_cond = is_at_resistance & is_bearish_engulfing
        signals[sell_cond] = -1
        signals[sell_cond.shift(5).fillna(False)] = 1
        return signals

class RsiOverboughtMacdConfirmStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "RSI Overbought at Resistance with MACD Confirmation"
    
    @property
    def description(self) -> str:
        return ("A confluence strategy that shorts when price is at a major resistance level (200 EMA), RSI is deeply overbought (>70), and MACD confirms bearish momentum with a downward cross.\n"
                "*Best Market:* Trending markets experiencing sharp rallies. The combination of indicators aims to find the exhaustion point of a relief rally within a larger downtrend.")

    def generate_signals(self) -> pd.Series:
        self.df.ta.ema(length=200, append=True)
        self.df.ta.rsi(length=14, append=True)
        self.df.ta.macd(fast=12, slow=26, signal=9, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        is_at_resistance = abs(self.df['Close'] - self.df['EMA_200']) / self.df['EMA_200'] < 0.02
        is_rsi_overbought = self.df['RSI_14'] > 70
        is_macd_cross_down = (self.df['MACD_12_26_9'] < self.df['MACDs_12_26_9']) & \
                             (self.df['MACD_12_26_9'].shift(1) >= self.df['MACDs_12_26_9'].shift(1))

        sell_cond = is_at_resistance & is_rsi_overbought & is_macd_cross_down
        signals[sell_cond] = -1
        signals[(self.df['RSI_14'] < 30)] = 1
        return signals

class VwapRejectionStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "VWAP Rejection at Resistance"
    
    @property
    def description(self) -> str:
        return ("An intraday strategy using VWAP as dynamic resistance. It shorts when price rallies to VWAP but is rejected, confirmed by a strong bearish candle.\n"
                "*Best Market:* High-volume intraday markets where VWAP is a key rejection point. Best on days that open and establish a clear downtrend.")

    def generate_signals(self) -> pd.Series:
        self.df.ta.vwap(append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        price_crosses_below_vwap = (self.df['Close'] < self.df['VWAP_D']) & (self.df['Close'].shift(1) >= self.df['VWAP_D'].shift(1))
        is_bearish_candle = self.df['Close'] < self.df['Open']

        sell_cond = price_crosses_below_vwap & is_bearish_candle
        signals[sell_cond] = -1
        signals[(self.df['Close'] > self.df['VWAP_D']) & (self.df['Close'].shift(1) <= self.df['VWAP_D'].shift(1))] = 1
        return signals

class StochasticFibResistanceStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "Fibonacci Resistance with Stochastic Cross"

    @property
    def description(self) -> str:
        return ("In a downtrend, shorts rallies to the 61.8% Fibonacci resistance level, with entry confirmed by a bearish Stochastic crossover in the overbought zone.\n"
                "*Best Market:* Clearly trending markets with predictable wave structures. It aims to enter at the end of a corrective rally in a downtrend.")

    def generate_signals(self) -> pd.Series:
        self.df.ta.stoch(k=14, d=3, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        highest_high = self.df['High'].rolling(50).max()
        lowest_low = self.df['Low'].rolling(50).min()
        fib_level_618 = lowest_low + 0.618 * (highest_high - lowest_low)

        is_at_fib_resistance = abs(self.df['Close'] - fib_level_618) / fib_level_618 < 0.01
        stoch_cross_down_overbought = (self.df['STOCHk_14_3_3'] < self.df['STOCHd_14_3_3']) & \
                                     (self.df['STOCHk_14_3_3'].shift(1) >= self.df['STOCHd_14_3_3'].shift(1)) & \
                                     (self.df['STOCHk_14_3_3'] > 80)

        sell_cond = is_at_fib_resistance & stoch_cross_down_overbought
        signals[sell_cond] = -1
        signals[(self.df['STOCHk_14_3_3'] > self.df['STOCHd_14_3_3']) & (self.df['STOCHk_14_3_3'].shift(1) <= self.df['STOCHd_14_3_3'].shift(1)) & (self.df['STOCHk_14_3_3'] < 20)] = 1
        return signals

class SupertrendFlipSupplyZoneStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "Supertrend Flip at Supply Zone"

    @property
    def description(self) -> str:
        return ("Identifies a supply zone (proxied by a 50-period high) and waits for the Supertrend indicator to flip bearish, confirming a potential trend reversal from resistance.\n"
                "*Best Market:* Markets transitioning from an uptrend or consolidation into a new downtrend. It's designed to catch early trend reversals from significant price highs.")

    def generate_signals(self) -> pd.Series:
        self.df.ta.supertrend(length=10, multiplier=2, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        is_in_supply_zone = self.df['Close'] > self.df['High'].rolling(50).max() * 0.98
        supertrend_flips_bearish = (self.df['SUPERTd_10_2.0'] == -1) & (self.df['SUPERTd_10_2.0'].shift(1) == 1)

        sell_cond = is_in_supply_zone & supertrend_flips_bearish
        signals[sell_cond] = -1
        signals[(self.df['SUPERTd_10_2.0'] == 1) & (self.df['SUPERTd_10_2.0'].shift(1) == -1)] = 1
        return signals

class AoDivergenceResistanceStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "Bearish AO Divergence at Resistance"

    @property
    def description(self) -> str:
        return ("Shorts when the price makes a new high but the Awesome Oscillator (AO) makes a lower high, indicating weakening bullish momentum at a resistance level (100 EMA).\n"
                "*Best Market:* Markets showing signs of trend exhaustion at the top. Excellent for spotting potential reversals where upward momentum is fading at a key resistance area.")

    def generate_signals(self) -> pd.Series:
        self.df.ta.ema(length=100, append=True)
        self.df.ta.ao(append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        is_at_resistance = abs(self.df['Close'] - self.df['EMA_100']) / self.df['EMA_100'] < 0.02
        bearish_divergence = (self.df['High'] > self.df['High'].shift(1)) & (self.df['AO_5_34'] < self.df['AO_5_34'].shift(1))

        sell_cond = is_at_resistance & bearish_divergence
        signals[sell_cond] = -1
        signals[(self.df['AO_5_34'] > 0) & (self.df['AO_5_34'].shift(1) <= 0)] = 1
        return signals

class KcUpperBandMfiStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "Keltner Channel Upper Band with MFI"

    @property
    def description(self) -> str:
        return ("A mean-reversion strategy that shorts when price touches or breaks the upper Keltner Channel band, with confirmation from an overbought Money Flow Index (MFI > 80).\n"
                "*Best Market:* Ranging or choppy markets where prices tend to revert to the mean. MFI adds a volume-based confirmation to avoid shorting into a strong breakout.")

    def generate_signals(self) -> pd.Series:
        self.df.ta.kc(length=20, scalar=2, append=True)
        self.df.ta.mfi(length=14, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        price_at_upper_kc = self.df['Close'] >= self.df['KCUe_20_2']
        mfi_overbought = self.df['MFI_14'] > 80

        sell_cond = price_at_upper_kc & mfi_overbought
        signals[sell_cond] = -1
        signals[self.df['Close'] <= self.df['KCLe_20_2']] = 1
        return signals

class IchimokuKumoResistanceStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "Ichimoku Kumo Resistance Rejection"

    @property
    def description(self) -> str:
        return ("A comprehensive trend strategy that shorts when price, in a downtrend, rallies to the bottom of the Ichimoku Cloud (Kumo), which acts as a strong resistance area.\n"
                "*Best Market:* Strong, established downtrending markets where the price is consistently staying below the Ichimoku Cloud. This strategy shorts structured rallies within that trend.")

    def generate_signals(self) -> pd.Series:
        ichimoku_df = self.df.ta.ichimoku(append=True)[0]
        self.df = self.df.join(ichimoku_df)
        signals = pd.Series(0, index=self.df.index).copy()

        price_below_cloud = (self.df['Close'] < self.df['ISA_9_26_52']) & (self.df['Close'] < self.df['ISB_26_52'])
        price_touches_kumo_bottom = (self.df['High'] >= self.df['ISB_26_52']) & (self.df['Close'] < self.df['ISB_26_52'])
        
        sell_cond = price_below_cloud.shift(1) & price_touches_kumo_bottom
        signals[sell_cond] = -1
        signals[self.df['Close'] > self.df['IKS_26']] = 1
        return signals

class ThreeBlackCrowsStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "Three Black Crows from Resistance"

    @property
    def description(self) -> str:
        return ("A classic candlestick pattern strategy that shorts after three consecutive, long-bodied red candles form from a resistance level (50 EMA), signaling a strong bearish reversal.\n"
                "*Best Market:* Markets that are beginning a new downtrend or showing a decisive rejection from a resistance level. The pattern signifies a strong shift in momentum to the downside.")

    def generate_signals(self) -> pd.Series:
        self.df.ta.ema(length=50, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        is_red1 = self.df['Close'].shift(2) < self.df['Open'].shift(2)
        is_red2 = self.df['Close'].shift(1) < self.df['Open'].shift(1)
        is_red3 = self.df['Close'] < self.df['Open']
        
        lower_closes = (self.df['Close'] < self.df['Close'].shift(1)) & (self.df['Close'].shift(1) < self.df['Close'].shift(2))
        lower_opens = (self.df['Open'] < self.df['Open'].shift(1)) & (self.df['Open'].shift(1) < self.df['Open'].shift(2))
        
        opens_in_body = (self.df['Open'].shift(1) < self.df['Open'].shift(2)) & (self.df['Open'].shift(1) > self.df['Close'].shift(2)) & \
                        (self.df['Open'] < self.df['Open'].shift(1)) & (self.df['Open'] > self.df['Close'].shift(1))

        is_at_resistance = abs(self.df['Open'].shift(2) - self.df['EMA_50'].shift(2)) / self.df['EMA_50'].shift(2) < 0.02
        
        sell_cond = is_red1 & is_red2 & is_red3 & lower_closes & lower_opens & opens_in_body & is_at_resistance
        signals[sell_cond] = -1
        signals[self.df['Close'] > self.df['Open']] = 1
        return signals

class DoubleTopVolumeStrategy(BaseStrategy):
    @property
    def name(self) -> str:
        return "Double Top at Resistance with Volume Decline"
    
    @property
    def description(self) -> str:
        return ("Identifies a classic double top reversal pattern at a resistance zone (50 EMA), with a required volume decline on the second high, showing buyer exhaustion.\n"
                "*Best Market:* Any market, but particularly effective at the end of an uptrend. It identifies a classic reversal pattern confirmed by the drying up of buying pressure.")

    def generate_signals(self) -> pd.Series:
        self.df.ta.ema(length=50, append=True)
        self.df.ta.sma(close='Volume', length=20, append=True, col_name='Volume_SMA_20')
        signals = pd.Series(0, index=self.df.index).copy()

        high_10 = self.df['High'].rolling(10).max()
        is_new_high = self.df['High'] >= high_10
        potential_second_high = (self.df['High'].shift(1) < high_10.shift(2)) & \
                                (is_new_high) & \
                                (abs(self.df['High'] - high_10.shift(2)) / high_10.shift(2) < 0.01)

        volume_decline = self.df['Volume'] < self.df['Volume_SMA_20']
        is_at_resistance = abs(self.df['Close'] - self.df['EMA_50']) / self.df['EMA_50'] < 0.02

        sell_cond = potential_second_high & volume_decline & is_at_resistance
        signals[sell_cond] = -1
        signals[sell_cond.shift(10).fillna(False)] = 1
        return signals

# --- END: 10 NEW BEARISH STRATEGIES ---



# --- START: 5 NEW GREEN CANDLE/RALLY STRATEGIES (SHORT) ---

class GreenCandleATRRallySellStrategy(BaseStrategy):
    """
    Shorts after a significantly large green candle (measured by ATR) when RSI is overbought.
    - Sell/Short when a green candle's body is > 2x ATR and RSI is > 80.
    - Buy/Cover when RSI falls back below 60.
    """
    @property
    def name(self) -> str:
        return "Green Candle ATR Rally Sell"

    @property
    def description(self) -> str:
        return (
            "This strategy identifies a sharp rally by looking for a large green candle relative to recent volatility (ATR) "
            "combined with an overbought RSI condition. It aims to sell at a point of potential exhaustion and buy back on the initial pullback.\n"
            "*Best Market:* Volatile markets where sharp, greed-driven rallies are common."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.atr(length=14, append=True)
        self.df.ta.rsi(length=14, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        # Sell condition: Large green candle body + overbought RSI
        sell_cond = (self.df['Close'] > self.df['Open']) & \
                    ((self.df['Close'] - self.df['Open']) > 2 * self.df['ATRr_14']) & \
                    (self.df['RSI_14'] > 80)

        # Buy to Cover condition: RSI falls to a neutral level
        buy_cond = (self.df['RSI_14'] < 60)

        signals[sell_cond] = -1
        signals[buy_cond] = 1
        
        return signals

class BollingerBandRallyReversalStrategy(BaseStrategy):
    """
    Shorts when the price closes above the upper Bollinger Band.
    - Sell/Short when Close is above the upper Bollinger Band.
    - Buy/Cover when Close crosses back below the middle Bollinger Band (the moving average).
    """
    @property
    def name(self) -> str:
        return "Bollinger Band Rally Reversal"

    @property
    def description(self) -> str:
        return (
            "This strategy uses Bollinger Bands to identify statistically significant upward moves. It shorts when the price is 'too high' "
            "relative to its recent history and buys back when the price reverts back to its short-term mean.\n"
            "*Best Market:* Ranging or moderately trending markets. Avoid in very strong, sustained uptrends where price can 'walk the band'."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.bbands(length=20, std=2, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        # Sell condition: Price closes above the upper band
        sell_cond = (self.df['Close'] > self.df['BBU_20_2.0'])

        # Buy to Cover condition: Price crosses back below the middle band (mean reversion)
        buy_cond = (self.df['Close'] < self.df['BBM_20_2.0']) & \
                   (self.df['Close'].shift(1) >= self.df['BBM_20_2.0'].shift(1))

        signals[sell_cond] = -1
        signals[buy_cond] = 1
        
        return signals

class VolumeClimaxSellStrategy(BaseStrategy):
    """
    Shorts after 3 consecutive green candles where the last candle has climactic volume.
    - Sell/Short after 3+ green candles, with the last candle's volume > 2x average volume.
    - Buy/Cover on the first subsequent red candle.
    """
    @property
    def name(self) -> str:
        return "Volume Climax Sell"

    @property
    def description(self) -> str:
        return (
            "This strategy looks for signs of a 'buying climax' - a period of euphoric buying that often precedes a reversal. "
            "It's identified by a series of up-days culminating in a massive volume spike.\n"
            "*Best Market:* Any market, but it's particularly useful for identifying tops after euphoric buying events."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.sma(close='Volume', length=20, append=True, col_name='Volume_SMA_20')
        signals = pd.Series(0, index=self.df.index).copy()

        # Sell condition: 3 green candles + high volume on the last one
        sell_cond = (self.df['Close'] > self.df['Open']) & \
                    (self.df['Close'].shift(1) > self.df['Open'].shift(1)) & \
                    (self.df['Close'].shift(2) > self.df['Open'].shift(2)) & \
                    (self.df['Volume'] > 2 * self.df['Volume_SMA_20'])

        # Buy to Cover condition: The first red candle appears (a sign the pullback has started)
        buy_cond = (self.df['Close'] < self.df['Open'])

        signals[sell_cond] = -1
        signals[buy_cond] = 1
        
        return signals

class RisingStarStochasticSellStrategy(BaseStrategy):
    """
    Attempts to 'short a rising star' by selling on an extreme upward candle when Stochastics are deeply overbought.
    - Sell/Short on a green candle with body > 3x ATR and Stochastic %K > 90.
    - Buy/Cover when Stochastic %K crosses back below %D.
    """
    @property
    def name(self) -> str:
        return "Rising Star Stochastic Sell"

    @property
    def description(self) -> str:
        return (
            "A high-risk, high-reward strategy that tries to sell at the point of maximum bullishness. It combines an extreme price rally (ATR) "
            "with a deeply overbought momentum indicator (Stochastic).\n"
            "*Best Market:* Volatile markets. This is an aggressive strategy for experienced traders."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.atr(length=14, append=True)
        self.df.ta.stoch(high='High', low='Low', close='Close', k=14, d=3, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        # Sell condition: Huge green candle + deeply overbought stochastic
        sell_cond = (self.df['Close'] > self.df['Open']) & \
                    ((self.df['Close'] - self.df['Open']) > 3 * self.df['ATRr_14']) & \
                    (self.df['STOCHk_14_3_3'] > 90)

        # Buy to Cover condition: Stochastic momentum crossover indicates the pullback is underway
        buy_cond = (self.df['STOCHk_14_3_3'] < self.df['STOCHd_14_3_3']) & \
                   (self.df['STOCHk_14_3_3'].shift(1) >= self.df['STOCHd_14_3_3'].shift(1))

        signals[sell_cond] = -1
        signals[buy_cond] = 1
        
        return signals

class RateOfChangeRallySellStrategy(BaseStrategy):
    """
    Shorts when the Rate of Change (ROC) indicates a sharp, short-term rally.
    - Sell/Short when 3-period ROC is greater than +5% and the candle is green.
    - Buy/Cover when 3-period ROC turns negative.
    """
    @property
    def name(self) -> str:
        return "Rate of Change Rally Sell"

    @property
    def description(self) -> str:
        return (
            "This strategy uses the Rate of Change (ROC) indicator to quantify the speed of a price rally. It sells when the price has risen "
            "very quickly over a short period, anticipating a snap-back.\n"
            "*Best Market:* Markets that exhibit sharp but short-lived rallies."
        )

    def generate_signals(self) -> pd.Series:
        self.df.ta.roc(length=3, append=True)
        signals = pd.Series(0, index=self.df.index).copy()

        # Sell condition: Sharp, fast rally confirmed by ROC
        sell_cond = (self.df['ROC_3'] > 5) & (self.df['Close'] > self.df['Open'])

        # Buy to Cover condition: Momentum turns negative again
        buy_cond = (self.df['ROC_3'] < 0)

        signals[sell_cond] = -1
        signals[buy_cond] = 1
        
        return signals

# --- END: 5 NEW GREEN CANDLE/RALLY STRATEGIES (SHORT) ---


# Dictionary to easily access strategies by name
STRATEGIES = {
    # Original Strategies
    "trend": TrendFollowingStrategy,
    "mean_reversion": MeanReversionStrategy,
    "breakout": BreakoutStrategy,
    "momentum": MomentumStrategy,
    "volume": VolumeWeightedStrategy,

    # --- 5 NEW BEAR/RED CANDLE STRATEGIES ---
    "red_candle_atr_dip": RedCandleATRBuyTheDipStrategy,
    "bb_crash_reversal": BollingerBandCrashReversalStrategy,
    "volume_climax_reversal": VolumeClimaxReversalStrategy,
    "stochastic_knife_catch": FallingKnifeStochasticCatchStrategy,
    "roc_dip_buy": RateOfChangeDipBuyStrategy,
    
    
    # --- 10 NEW PROFESSIONAL SCALPING STRATEGIES ---
    "pro_vwap_ema": VwapEmaScalpStrategy,
    "pro_bb_squeeze": BollingerBandSqueezeBreakoutStrategy,
    "pro_rsi_filter": RsiTrendFilterScalpStrategy,
    "pro_ha_macd": HeikinAshiMacdScalpStrategy,
    "pro_smi_momentum": SmiScalpStrategy,
    "pro_obv_confirm": ObvBreakoutScalpStrategy,
    "pro_pivot_reversal": PivotPointReversalScalpStrategy,
    "pro_keltner_adx": KeltnerAdxScalpStrategy,
    "pro_chop_filter": ChoppinessFilteredScalpStrategy,
    "pro_laguerre_rsi": LaguerreRsiScalpStrategy,
    
    # --- 10 NEW SCALPING STRATEGIES FOR FUTURES ---
    "dual_ema_volume_scalp": DualEMAVolumeScalpStrategy,
    "rsi_pullback_scalp": RSIPullbackScalpStrategy,
    "vwap_bands_scalp": VWAPBandsScalpStrategy,
    "atr_trailing_stop_scalp": ATRTrailingStopScalpStrategy,
    "momentum_divergence_scalp": MomentumDivergenceScalpStrategy,
    "pivot_point_reversal_scalp": PivotPointReversalScalpStrategy,
    "tick_volume_breakout_scalp": TickVolumeBreakoutScalpStrategy,
    "renko_bar_reversal_scalp": RenkoBarReversalScalpStrategy,
    "market_profile_poc_rejection_scalp": MarketProfilePOCRejectionScalpStrategy,
    "order_flow_imbalance_scalp": OrderFlowImbalanceScalpStrategy,
    "candlestick_pattern_scalp": CandlestickPatternScalpStrategy,
    "price_action_break_retest_scalp": PriceActionBreakRetestScalpStrategy,
    "fibonacci_retracement_scalp": FibonacciRetracementScalpStrategy,
    
   
    # --- 10 NEW BULLISH STRATEGIES ---
    "bull_engulfing_support": SupportBounceEngulfingStrategy,
    "bull_rsi_macd_support": RsiOversoldMacdConfirmStrategy,
    "bull_vwap_reclaim": VwapReclaimStrategy,
    "bull_fib_stoch_support": StochasticFibRetracementStrategy,
    "bull_supertrend_demand": SupertrendFlipDemandZoneStrategy,
    "bull_cci_divergence": CciDivergenceSupportStrategy,
    "bull_kc_mfi_bounce": KcLowerBandMfiStrategy,
    "bull_ichimoku_kumo_bounce": IchimokuKumoSupportStrategy,
    "bull_hma_adx_support": HullMaAdxSupportStrategy,
    "bull_double_bottom_volume": DoubleBottomVolumeStrategy,

    # --- 10 NEW BEARISH STRATEGIES ---
    "short_engulfing_resistance": ResistanceRejectionEngulfingStrategy,
    "short_rsi_macd_resistance": RsiOverboughtMacdConfirmStrategy,
    "short_vwap_rejection": VwapRejectionStrategy,
    "short_fib_stoch_resistance": StochasticFibResistanceStrategy,
    "short_supertrend_supply": SupertrendFlipSupplyZoneStrategy,
    "short_ao_divergence": AoDivergenceResistanceStrategy,
    "short_kc_mfi_rejection": KcUpperBandMfiStrategy,
    "short_ichimoku_kumo_rejection": IchimokuKumoResistanceStrategy,
    "short_three_black_crows": ThreeBlackCrowsStrategy,
    "short_double_top_volume": DoubleTopVolumeStrategy,
    
    
    # --- 5 NEW GREEN CANDLE/RALLY STRATEGIES (SHORT) ---
    "green_candle_atr_sell": GreenCandleATRRallySellStrategy,
    "bb_rally_reversal": BollingerBandRallyReversalStrategy,
    "volume_climax_sell": VolumeClimaxSellStrategy,
    "stochastic_star_sell": RisingStarStochasticSellStrategy,
    "roc_rally_sell": RateOfChangeRallySellStrategy,
}

