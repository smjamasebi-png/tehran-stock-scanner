
from data.market_data import get_market_watch, get_daily_history

print("در حال دریافت اطلاعات بازار...")

market = get_market_watch()

print("تعداد کل نمادها:", len(market))

# جست‌وجوی دقیق نماد خودرو
matches = market[
    market["symbol"].astype(str).str.strip() == "خودرو"
]

print("\nنتیجه جست‌وجوی دقیق خودرو:")
print(matches[["symbol", "name", "ins_code", "close", "last"]].to_string(index=False))

if len(matches) != 1:
    print("\nتعداد نمادهای دقیقاً منطبق با خودرو:", len(matches))
    print("برای جلوگیری از انتخاب اشتباه، سابقه دریافت نشد.")
else:
    ins_code = matches.iloc[0]["ins_code"]

    print("\nکد نماد خودرو:", ins_code)
    print("در حال دریافت سابقه روزانه...")

    history = get_daily_history(ins_code)

    print("\nتعداد روزهای سابقه معتبر:", len(history))

    if not history.empty:
        print("اولین تاریخ:", history.iloc[0]["date"])
        print("آخرین تاریخ:", history.iloc[-1]["date"])
        print("آخرین قیمت پایانی:", history.iloc[-1]["close"])

        print("\n۱۰ روز آخر:")
        print(history.tail(10).to_string(index=False))
    else:
        print("سابقه معتبر برای این نماد دریافت نشد.")
