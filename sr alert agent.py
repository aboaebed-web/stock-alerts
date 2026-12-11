"""
وكيل مراقبة الدعم والمقاومة للأسهم الأمريكية
يعمل مرة واحدة يومياً بعد إغلاق السوق، ويرسل تنبيه تيليجرام
فقط إذا اقترب السهم من دعم/مقاومة أو اخترقه.

المتطلبات:
    pip install yfinance numpy requests anthropic

متغيرات البيئة:
    TELEGRAM_BOT_TOKEN   (من @BotFather)
    TELEGRAM_CHAT_ID     (رقم محادثتك)
    ANTHROPIC_API_KEY    (اختياري: لكتابة توصية مختصرة بواسطة Claude)
"""
import os
import numpy as np
import requests
import yfinance as yf

WATCHLIST = ["AAPL", "NVDA", "MSFT", "TSLA", "AMZN"]  # عدّلها كما تشاء

PERIOD = "1y"        # فترة البيانات لحساب المستويات
PIVOT_WINDOW = 5     # عدد الشموع حول القمة/القاع لاعتمادها
CLUSTER_PCT = 0.015  # دمج المستويات المتقاربة (1.5%)
MIN_TOUCHES = 2      # أقل عدد لمسات ليُعتمد المستوى
NEAR_PCT = 0.01      # التنبيه إذا كان السعر ضمن 1% من المستوى


def find_levels(df):
    """يستخرج مستويات الدعم/المقاومة من القمم والقيعان ويدمج المتقارب منها."""
    highs, lows = df["High"].values, df["Low"].values
    w = PIVOT_WINDOW
    pivots = []
    for i in range(w, len(df) - w):
        if highs[i] == highs[i - w : i + w + 1].max():
            pivots.append(float(highs[i]))
        if lows[i] == lows[i - w : i + w + 1].min():
            pivots.append(float(lows[i]))
    pivots.sort()

    clusters = []
    for p in pivots:
        if clusters and p / np.mean(clusters[-1]) - 1 <= CLUSTER_PCT:
            clusters[-1].append(p)
        else:
            clusters.append([p])
    return [(float(np.mean(c)), len(c)) for c in clusters if len(c) >= MIN_TOUCHES]


def check_symbol(sym):
    df = yf.Ticker(sym).history(period=PERIOD)
    if len(df) < 60:
        return []
    price, prev = float(df["Close"].iloc[-1]), float(df["Close"].iloc[-2])
    alerts = []
    for level, touches in find_levels(df):
        kind = "مقاومة" if level >= price else "دعم"
        if (prev - level) * (price - level) < 0:
            event = "اختراق صاعد للمستوى" if price > level else "كسر هابط للمستوى"
        elif abs(price / level - 1) <= NEAR_PCT:
            event = f"اقتراب من {kind}"
        else:
            continue
        alerts.append(
            {"symbol": sym, "price": price, "level": level,
             "touches": touches, "event": event}
        )
    return alerts


def claude_note(alert):
    """توصية مختصرة من Claude (اختياري)."""
    if not os.getenv("ANTHROPIC_API_KEY"):
        return ""
    import anthropic

    client = anthropic.Anthropic()
    prompt = (
        f"سهم {alert['symbol']} سعره {alert['price']:.2f} والحدث: {alert['event']} "
        f"عند {alert['level']:.2f} (لُمس {alert['touches']} مرات). "
        "اكتب بالعربية في سطرين: السيناريو المحتمل، وما الذي يؤكده أو يلغيه. "
        "بدون وعود، وبدون نصيحة مالية قطعية."
    )
    msg = client.messages.create(
        model="claude-sonnet-5-5",
        max_tokens=300,
        messages=[{"role": "user", "content": prompt}],
    )
    return msg.content[0].text.strip()


def send_telegram(text):
    token, chat = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat, "text": text},
        timeout=30,
    )


def main():
    all_alerts = []
    for sym in WATCHLIST:
        try:
            all_alerts += check_symbol(sym)
        except Exception as e:  # لا نوقف الباقي بسبب سهم واحد
            print(f"{sym}: {e}")

    if not all_alerts:
        print("لا توجد تنبيهات اليوم.")
        return  # لا نرسل شيئاً

    for a in all_alerts:
        text = (
            f"📈 {a['symbol']}\n"
            f"{a['event']}: {a['level']:.2f}\n"
            f"آخر إغلاق: {a['price']:.2f} | عدد اللمسات: {a['touches']}\n"
        )
        note = claude_note(a)
        if note:
            text += f"\n{note}\n"
        text += "\n⚠️ تحليل مساعد وليس نصيحة مالية."
        send_telegram(text)


if __name__ == "__main__":
    main()
