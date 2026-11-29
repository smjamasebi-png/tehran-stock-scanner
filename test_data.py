
from data.market_data import get_market_watch, get_daily_history

print("در حال دریافت اطلاعات بازار...")

try:
    market = get_market_watch()

    print("\nاتصال به بازار موفق بود.")
    print("تعداد نمادهای دریافت‌شده:", len(market))

    print("\nنمونه ۵ نماد:")
    print(market[["symbol", "close", "last", "volume"]].head())

    # پیدا کردن نماد خودرو
    khodro = market[
        market["symbol"].astype(str).str.contains("خودرو", na=False)
    ]

    if khodro.empty:
        print("\nنماد خودرو در فهرست بازار پیدا نشد.")
    else:
        ins_code = khodro.iloc[0]["ins_code"]

        print("\nدر حال دریافت سابقه روزانه خودرو...")
        history = get_daily_history(ins_code)

        print("تعداد روزهای سابقه معتبر:", len(history))

        if not history.empty:
            print("آخرین تاریخ:", history.iloc[-1]["date"])
            print("آخرین قیمت پایانی:", history.iloc[-1]["close"])
            print("\n۵ روز آخر:")
            print(history.tail(5))

except Exception as error:
    print("\nخطا در دریافت اطلاعات:")
    print(error)
    raise
