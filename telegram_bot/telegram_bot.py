"""
FIXED TELEGRAM BOT - Handles small capital properly
Uses more intelligent capital allocation
"""

import sys
import io
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

import os
import logging
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, ConversationHandler
from dotenv import load_dotenv
import yfinance as yf

from ai_trading_system import TradingSystemOrchestrator, TwoEngineConfig
from stock_sector_lookup import detect_sector

load_dotenv()

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

config = TwoEngineConfig(
    capital=10_00_000,
    enable_engine1=True,
    enable_engine2=True,
    auto_log_trades=False
)
trading_system = TradingSystemOrchestrator(config)

CAPITAL, STOCK = range(2)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Welcome"""
    user_name = update.effective_user.first_name
    
    msg = f"""
🎉 Welcome {user_name}!

💡 NO MORE BROKER FEES!
I'm your FREE AI Trading Advisor!

🚀 HOW IT WORKS:

STEP 1: Enter your trading capital
Example: 50000 (for Rs 50 thousand)

STEP 2: Send stock symbol
Example: RELIANCE

You'll get complete trade analysis with real profit in rupees!

💰 Enter your capital amount now:
(Recommended: Rs 30,000 or more)
    """
    
    await update.message.reply_text(msg)
    return CAPITAL


async def receive_capital(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Get capital"""
    try:
        capital = float(update.message.text.replace(',', '').strip())
        
        if capital < 5000:
            await update.message.reply_text(
                "⚠️ Minimum capital is Rs 5,000\n\nPlease enter at least Rs 5,000:"
            )
            return CAPITAL
        
        context.user_data['capital'] = capital
        
        msg = f"""
✅ Perfect!

💰 Your Capital: Rs {capital:,.0f}

Now send me a stock symbol:

Examples:
• RELIANCE
• TCS  
• HDFCBANK
• INFY

Type the stock symbol now:
        """
        
        await update.message.reply_text(msg)
        return STOCK
        
    except ValueError:
        await update.message.reply_text("❌ Please enter numbers only!\n\nExample: 50000")
        return CAPITAL


async def receive_stock(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Analyze stock"""
    symbol = update.message.text.strip().upper().replace('.NS', '').replace('.BO', '')
    capital = context.user_data.get('capital', 50000)
    
    if len(symbol) < 2 or len(symbol) > 20:
        await update.message.reply_text("❌ Invalid symbol!\n\nSend a valid stock like: RELIANCE")
        return STOCK
    
    processing = await update.message.reply_text(
        f"🔍 Analyzing {symbol}...\n\n"
        f"💰 Capital: Rs {capital:,.0f}\n"
        f"⏳ Please wait 10-15 seconds..."
    )
    
    try:
        sector = detect_sector(symbol)
        if sector == 'UNKNOWN':
            sector = 'OTHER'
        
        logger.info(f"Analyzing {symbol} with capital {capital}")
        
        result = trading_system.analyze_stock(
            symbol=symbol,
            sector=sector,
            index='NIFTY'
        )
        
        if result.get('error'):
            await processing.edit_text(f"❌ {result['error']}\n\nTry another stock:")
            return STOCK
        
        output = format_simple(result, symbol, capital)
        
        await processing.edit_text(output)
        
        await update.message.reply_text(
            "🔄 Analyze another stock?\n\n"
            "Send another symbol or /start to reset capital"
        )
        
        return STOCK
        
    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        await processing.edit_text("❌ Error occurred!\n\nTry another stock:")
        return STOCK


def format_simple(result: dict, symbol: str, capital: float) -> str:
    """Simple formatting with smart capital allocation"""
    
    # Get real stock price
    try:
        ticker = yf.Ticker(f"{symbol}.NS")
        hist = ticker.history(period='1d')
        if not hist.empty:
            current_price = hist['Close'].iloc[-1]
        else:
            ticker = yf.Ticker(f"{symbol}.BO")
            hist = ticker.history(period='1d')
            current_price = hist['Close'].iloc[-1] if not hist.empty else 0
    except:
        current_price = 0
    
    if current_price == 0:
        return f"❌ Could not fetch price for {symbol}\n\nTry another stock or check symbol is correct."
    
    signals = result.get('signals', [])
    regime = result.get('regime', 'UNKNOWN')
    
    # Calculate ENGINE 1
    e1_entry = current_price * 1.02
    e1_sl = e1_entry * 0.97
    e1_target = e1_entry * 1.08
    e1_reason = "Estimated"
    
    # Calculate ENGINE 2
    e2_entry = current_price * 1.05
    e2_sl = e2_entry * 0.95
    e2_t1 = e2_entry * 1.15
    e2_t2 = e2_entry * 1.30
    e2_reason = "Estimated"
    
    # Use AI signals if available
    for sig_data in signals:
        signal = sig_data.get('signal')
        if not signal:
            continue
        
        engine_type = signal.engine_type
        
        if 'MICRO' in engine_type or 'ENGINE1' in engine_type:
            e1_entry = signal.entry
            e1_sl = signal.stoploss
            e1_target = signal.target_1
            e1_reason = "AI Signal"
        elif 'BIG' in engine_type or 'RUNNER' in engine_type or 'ENGINE2' in engine_type:
            e2_entry = signal.entry
            e2_sl = signal.stoploss
            e2_t1 = signal.target_1
            risk = e2_entry - e2_sl
            e2_t2 = e2_entry + (risk * 3.0)
            e2_reason = "AI Signal"
    
    # Use FULL capital for EACH engine (showing 2 different strategies)
    # Not splitting capital - showing what happens if you use ALL capital in each
    invest1 = capital  # ALL capital in Engine 1
    invest2 = capital  # ALL capital in Engine 2
    
    # Engine 1 calculations  
    shares1 = int(invest1 / e1_entry)
    if shares1 == 0:
        invest1_actual = 0
        profit1 = 0
        loss1 = 0
    else:
        invest1_actual = invest1
        # Calculate profit on full investment
        profit1 = invest1_actual * ((e1_target - e1_entry) / e1_entry)
        loss1 = invest1_actual * ((e1_entry - e1_sl) / e1_entry)
    
    # Engine 2 calculations
    shares2 = int(invest2 / e2_entry)
    if shares2 == 0:
        invest2_actual = 0
        total_profit2 = 0
        loss2 = 0
        profit_t1 = 0
        profit_t2 = 0
        shares_t1 = 0
        shares_t2 = 0
    else:
        invest2_actual = invest2
        # T1: sell 50% at target 1
        profit_t1 = (invest2_actual * 0.5) * ((e2_t1 - e2_entry) / e2_entry)
        # T2: sell 50% at target 2
        profit_t2 = (invest2_actual * 0.5) * ((e2_t2 - e2_entry) / e2_entry)
        total_profit2 = profit_t1 + profit_t2
        loss2 = invest2_actual * ((e2_entry - e2_sl) / e2_entry)
        shares_t1 = int(shares2 * 0.5)
        shares_t2 = shares2 - shares_t1
    
    # Build output
    lines = []
    lines.append("="*35)
    lines.append(f"📊 {symbol} ANALYSIS")
    lines.append("="*35)
    lines.append("")
    lines.append(f"💰 Your Capital: Rs {capital:,.0f}")
    lines.append(f"📈 Current Price: Rs {current_price:.2f}")
    lines.append(f"📊 Market: {regime}")
    lines.append(f"🎯 AI Signals: {len(signals)}")
    lines.append("")
    lines.append("="*35)
    
    # Engine 1
    if shares1 > 0:
        lines.append("")
        lines.append("🎯 ENGINE 1 - Quick Profit (2-5 Days)")
        lines.append("")
        lines.append(f"💵 Capital Used: Rs {invest1_actual:,.0f}")
        lines.append(f"📦 Buy: {shares1} shares @ Rs {e1_entry:.2f}")
        lines.append(f"🛑 Stop Loss: Rs {e1_sl:.2f}")
        lines.append(f"🎯 Target: Rs {e1_target:.2f}")
        lines.append(f"💡 Status: {e1_reason}")
        lines.append("")
        lines.append(f"💰 Expected Profit: Rs {profit1:,.0f}")
        lines.append(f"⚠️ Max Risk: Rs {loss1:,.0f}")
        lines.append("")
        lines.append("="*35)
    
    # Engine 2
    if shares2 > 0:
        lines.append("")
        lines.append("🚀 ENGINE 2 - Big Runner (2-4 Weeks)")
        lines.append("")
        lines.append(f"💵 Capital Used: Rs {invest2_actual:,.0f}")
        lines.append(f"📦 Buy: {shares2} shares @ Rs {e2_entry:.2f}")
        lines.append(f"🛑 Stop Loss: Rs {e2_sl:.2f}")
        lines.append(f"🎯 Target 1: Rs {e2_t1:.2f} (sell 50%)")
        lines.append(f"🌟 Target 2: Rs {e2_t2:.2f} (sell 50%)")
        lines.append(f"💡 Status: {e2_reason}")
        lines.append("")
        lines.append(f"💰 Total Profit: Rs {total_profit2:,.0f}")
        lines.append(f"   At T1: Rs {profit_t1:,.0f}")
        lines.append(f"   At T2: Rs {profit_t2:,.0f}")
        lines.append(f"⚠️ Max Risk: Rs {loss2:,.0f}")
        lines.append("")
        lines.append("="*35)
    
    # Comparison
    lines.append("")
    lines.append("📊 STRATEGY COMPARISON")
    lines.append("")
    if shares1 > 0:
        lines.append(f"Engine 1 Profit: Rs {profit1:,.0f}")
    if shares2 > 0:
        lines.append(f"Engine 2 Profit: Rs {total_profit2:,.0f}")
    lines.append("")
    lines.append("Choose the strategy that fits your risk appetite!")
    
    return "\n".join(lines)


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancel"""
    await update.message.reply_text("👋 Bye! Send /start anytime!")
    return ConversationHandler.END


async def run_bot():
    """Run"""
    token = os.getenv('TELEGRAM_BOT_TOKEN')
    
    if not token:
        print("ERROR: No token!")
        return
    
    application = Application.builder().token(token).build()
    
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler('start', start)],
        states={
            CAPITAL: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_capital)],
            STOCK: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_stock)],
        },
        fallbacks=[CommandHandler('cancel', cancel)],
    )
    
    application.add_handler(conv_handler)
    
    await application.initialize()
    await application.start()
    await application.updater.start_polling()
    
    print("✅ Bot Started - FIXED VERSION")
    print("✅ Smart capital allocation")
    print("✅ Handles small capital correctly")
    print("Press Ctrl+C to stop.\n")
    
    import asyncio
    try:
        await asyncio.Event().wait()
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        await application.updater.stop()
        await application.stop()
        await application.shutdown()


def main():
    import asyncio
    if sys.platform == 'win32':
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(run_bot())


if __name__ == '__main__':
    main()
