import ccxt
import pandas as pd
import numpy as np
from datetime import datetime
import time
import requests
from ta.trend import ADXIndicator
from ta.volatility import AverageTrueRange

class BinanceTradingBot:
    def __init__(self, api_key, api_secret, telegram_token, telegram_chat_id, market_type='spot', test_mode=False):
        self.market_type = market_type.lower()
        
        try:
            self.exchange = ccxt.binance({
                'apiKey': api_key,
                'secret': api_secret,
                'enableRateLimit': True,
                'options': {
                    'defaultType': self.market_type,
                    'adjustForTimeDifference': True
                }
            })
            
            self.exchange.load_markets()
            print(f"✅ تم الاتصال بنجاح ببايناس - السوق: {self.market_type.upper()}")
            
        except Exception as e:
            print(f"❌ خطأ في الاتصال ببايناس: {e}")
            raise
        
        self.telegram_token = telegram_token
        self.telegram_chat_id = telegram_chat_id
        self.min_adx = 45
        self.buy_sell_ratio = 3
        
    def send_telegram_message(self, message):
        try:
            url = f"https://api.telegram.org/bot{self.telegram_token}/sendMessage"
            data = {
                "chat_id": self.telegram_chat_id,
                "text": message,
                "parse_mode": "HTML"
            }
            response = requests.post(url, data=data)
            if response.status_code == 200:
                print("✅ تم إرسال الرسالة إلى تلقرام")
                return True
            else:
                print(f"❌ فشل إرسال الرسالة: {response.text}")
                return False
        except Exception as e:
            print(f"❌ خطأ في إرسال رسالة تلقرام: {e}")
            return False
    
    def get_binance_symbols(self, min_volume_usdt=100000):
        try:
            markets = self.exchange.load_markets()
            valid_symbols = []
            for symbol in markets.keys():
                market = markets[symbol]
                if (symbol.endswith('/USDT') and 
                    market['active'] and 
                    market['spot'] == (self.market_type == 'spot')):
                    base = symbol.split('/')[0]
                    if not any(x in base for x in ['UP', 'DOWN', 'BULL', 'BEAR', 'LEVERAGE']):
                        valid_symbols.append(symbol)
            
            print(f"✅ تم جلب {len(valid_symbols)} عملة من بايناس")
            return valid_symbols
            
        except Exception as e:
            print(f"❌ خطأ في جلب العملات: {e}")
            return []
    
    def get_orderbook_ratio(self, symbol):
        try:
            orderbook = self.exchange.fetch_order_book(symbol, limit=100)
            total_bids = sum([bid[1] for bid in orderbook['bids'][:20]])
            total_asks = sum([ask[1] for ask in orderbook['asks'][:20]])
            if total_asks > 0:
                ratio = total_bids / total_asks
                return round(ratio, 2)
            return 0
        except Exception as e:
            return 0
    
    def get_ohlcv_data(self, symbol, timeframe='1h', limit=100):
        try:
            ohlcv = self.exchange.fetch_ohlcv(symbol, timeframe, limit=limit)
            df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
            return df
        except Exception as e:
            return None
    
    def is_at_bottom(self, df, threshold=0.10):
        try:
            if df is None or len(df) < 50:
                return False
            current_price = df['close'].iloc[-1]
            lowest_price = df['low'].min()
            highest_price = df['high'].max()
            price_range = highest_price - lowest_price
            if price_range > 0:
                position = (current_price - lowest_price) / price_range
                return position < threshold
            return False
        except Exception as e:
            return False
    
    def calculate_adx(self, df, period=14):
        try:
            if df is None or len(df) < period + 1:
                return 0
            adx_indicator = ADXIndicator(
                high=df['high'],
                low=df['low'],
                close=df['close'],
                window=period
            )
            adx_value = adx_indicator.adx().iloc[-1]
            return round(adx_value, 2) if not pd.isna(adx_value) else 0
        except Exception as e:
            return 0
    
    def identify_bullish_patterns(self, df):
        try:
            if df is None or len(df) < 3:
                return False, None
            candles = df.tail(3)
            if len(candles) >= 2:
                prev = candles.iloc[-2]
                curr = candles.iloc[-1]
                if (prev['close'] < prev['open'] and
                    curr['close'] > curr['open'] and
                    curr['open'] < prev['close'] and
                    curr['close'] > prev['open']):
                    return True, "Bullish Engulfing"
            last = df.iloc[-1]
            body = abs(last['close'] - last['open'])
            upper_shadow = last['high'] - max(last['close'], last['open'])
            lower_shadow = min(last['close'], last['open']) - last['low']
            if (lower_shadow > body * 2 and 
                upper_shadow < body * 0.5 and
                last['close'] > last['open']):
                return True, "Hammer"
            return False, None
        except Exception as e:
            return False, None
    
    def detect_fake_breakout(self, df):
        try:
            if df is None or len(df) < 30:
                return False
            resistance = df['high'].rolling(window=20).max().iloc[-3]
            current = df.iloc[-1]
            previous = df.iloc[-2]
            avg_volume = df['volume'].rolling(window=20).mean().iloc[-3]
            if (previous['high'] > resistance and 
                current['close'] < resistance and
                current['volume'] < avg_volume * 0.8):
                return True
            return False
        except Exception as e:
            return False
    
    def calculate_entry_exit_points(self, symbol, df):
        try:
            if df is None or len(df) < 20:
                return None
            current_price = df['close'].iloc[-1]
            atr_indicator = AverageTrueRange(
                high=df['high'],
                low=df['low'],
                close=df['close'],
                window=14
            )
            atr = atr_indicator.average_true_range().iloc[-1]
            resistance = df['high'].rolling(window=20).max().iloc[-1]
            support = df['low'].rolling(window=20).min().iloc[-1]
            entry_price = current_price
            tp1 = entry_price * 1.02
            tp2 = entry_price * 1.05
            tp3 = min(entry_price * 1.08, resistance)
            stop_loss = entry_price - (atr * 2)
            stop_loss = max(stop_loss, support)
            risk = entry_price - stop_loss
            reward = tp2 - entry_price
            risk_reward = reward / risk if risk > 0 else 0
            return {
                'entry': round(entry_price, 8),
                'tp1': round(tp1, 8),
                'tp2': round(tp2, 8),
                'tp3': round(tp3, 8),
                'stop_loss': round(stop_loss, 8),
                'risk_reward': round(risk_reward, 2),
                'support': round(support, 8),
                'resistance': round(resistance, 8)
            }
        except Exception as e:
            return None
    
    def analyze_coin(self, symbol):
        try:
            df = self.get_ohlcv_data(symbol, '1h', 100)
            if df is None or len(df) < 50:
                return None
            ratio = self.get_orderbook_ratio(symbol)
            if ratio < self.buy_sell_ratio:
                return None
            at_bottom = self.is_at_bottom(df)
            if not at_bottom:
                return None
            adx = self.calculate_adx(df)
            if adx < self.min_adx:
                return None
            is_bullish, pattern = self.identify_bullish_patterns(df)
            if not is_bullish:
                return None
            fake = self.detect_fake_breakout(df)
            if fake:
                return None
            print(f"✅ {symbol} تحقق جميع الشروط!")
            return {
                'ratio': ratio,
                'adx': adx,
                'pattern': pattern,
                'at_bottom': at_bottom,
                'df': df
            }
        except Exception as e:
            return None
    
    def format_signal_message(self, symbol, analysis, points):
        message = f"""
🚨 <b>توصية تداول جديدة</b> 🚨

💰 <b>العملة:</b> {symbol}
📊 <b>السوق:</b> {self.market_type.upper()}
⏰ <b>الوقت:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

━━━━━━━━━━━━━━━━━━━━

📈 <b>تحليل السوق:</b>
✅ نسبة الشراء/البيع: <b>{analysis['ratio']}x</b>
✅ مؤشر ADX: <b>{analysis['adx']}</b>
✅ نمط الشمعة: <b>{analysis['pattern']}</b>
✅ في القاع: <b>نعم</b>

━━━━━━━━━━━━━━━━━━━━

💵 <b>نقاط التداول:</b>

🟢 <b>نقطة الدخول:</b>
   ${points['entry']}

🎯 <b>أهداف الربح:</b>
   TP1: ${points['tp1']} (+2%)
   TP2: ${points['tp2']} (+5%)
   TP3: ${points['tp3']} (+8%)

🛑 <b>وقف الخسارة:</b>
   ${points['stop_loss']}

📊 <b>نسبة المخاطرة/العائد:</b> 1:{points['risk_reward']}

#تداول #بايناس #كريبتو
        """
        return message.strip()
    
    def run(self, scan_interval=300, auto_trade=False):
        print("\n" + "="*60)
        print("🚀 بدء تشغيل بوت التداول")
        print("="*60)
        print(f"📊 السوق: {self.market_type.upper()}")
        print(f"⏰ فحص كل: {scan_interval//60} دقيقة")
        print(f"🤖 التداول التلقائي: {'✅ مفعل' if auto_trade else '❌ معطل'}")
        print("="*60 + "\n")
        
        start_msg = f"""
🤖 <b>بوت التداول الآن قيد التشغيل!</b>

📊 السوق: {self.market_type.upper()}
⏰ الفحص: كل {scan_interval//60} دقيقة
🤖 التداول: {'✅ تلقائي' if auto_trade else '📢 توصيات فقط'}

سأبحث عن أفضل الفرص وأرسل لك التوصيات...
        """
        self.send_telegram_message(start_msg)
        
        signals_found = 0
        
        while True:
            try:
                print(f"\n{'='*60}")
                print(f"⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
                print(f"🔍 بدء فحص السوق...")
                print(f"{'='*60}\n")
                
                symbols = self.get_binance_symbols()
                
                if not symbols:
                    print("❌ لم يتم جلب أي عملات!")
                    time.sleep(60)
                    continue
                
                print(f"📊 سيتم فحص {min(50, len(symbols))} عملة...\n")
                
                for i, symbol in enumerate(symbols[:50], 1):
                    try:
                        print(f"[{i}/50] فحص {symbol}...", end=' ')
                        analysis = self.analyze_coin(symbol)
                        if analysis:
                            points = self.calculate_entry_exit_points(symbol, analysis['df'])
                            if points and points['risk_reward'] >= 2:
                                signals_found += 1
                                message = self.format_signal_message(symbol, analysis, points)
                                self.send_telegram_message(message)
                                time.sleep(3)
                        else:
                            print("❌")
                        time.sleep(1)
                    except Exception as e:
                        print(f"⚠️ خطأ: {e}")
                        continue
                
                print(f"\n{'='*60}")
                print(f"✅ اكتمل الفحص - تم العثور على {signals_found} فرصة")
                print(f"💤 انتظار {scan_interval//60} دقيقة...")
                print(f"{'='*60}\n")
                
                time.sleep(scan_interval)
                
            except KeyboardInterrupt:
                print("\n⛔ إيقاف البوت...")
                self.send_telegram_message("⛔ <b>تم إيقاف البوت</b>")
                break
            except Exception as e:
                print(f"❌ خطأ عام: {e}")
                time.sleep(60)


# التشغيل
if __name__ == "__main__":
    # ضع معلوماتك هنا
    API_KEY = "ضع_هنا_مفتاح_API"
    API_SECRET = "ضع_هنا_السر"
    TELEGRAM_TOKEN = "ضع_هنا_توكن_التلقرام"
    TELEGRAM_CHAT_ID = "ضع_هنا_معرف_المحادثة"
    
    try:
        bot = BinanceTradingBot(
            api_key=API_KEY,
            api_secret=API_SECRET,
            telegram_token=TELEGRAM_TOKEN,
            telegram_chat_id=TELEGRAM_CHAT_ID,
            market_type='spot',
            test_mode=False
        )
        
        bot.run(scan_interval=300, auto_trade=False)
    except Exception as e:
        print(f"❌ خطأ في تشغيل البوت: {e}")s