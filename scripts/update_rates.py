#!/usr/bin/env python3
"""Обновляет rates.json — цену 1 USDT в USD, EUR, AED и RUB.

Запускается по расписанию в GitHub Actions (.github/workflows/rates.yml).
Сайт читает rates.json со своего же адреса, поэтому браузер посетителя
не обращается к сторонним сервисам.

Источник: CoinGecko (рыночная цена USDT). Если он недоступен — курсы ЦБ РФ
(USDT считается равным 1 доллару). Наценка добавляется на сайте (MARKUP).
"""
import json
import pathlib
import sys
import urllib.request
from datetime import datetime, timezone, timedelta

CODES = ["USD", "EUR", "AED", "RUB"]
MARKET_URL = ("https://api.coingecko.com/api/v3/simple/price?ids=tether"
              "&vs_currencies=usd,eur,aed,rub&include_24hr_change=true&include_last_updated_at=true")
CBR_URL = "https://www.cbr-xml-daily.ru/daily_json.js"
OUT = pathlib.Path(__file__).resolve().parent.parent / "rates.json"
MSK = timezone(timedelta(hours=3))


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "rates-updater", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp)


def positive(x):
    return isinstance(x, (int, float)) and x > 0


def from_market(data):
    t = data.get("tether") or {}
    rows = {}
    for code in CODES:
        key = code.lower()
        price = t.get(key)
        if not positive(price):
            return None
        change = t.get(f"{key}_24h_change")
        rows[code] = {"price": round(float(price), 6), "change": round(float(change), 3) if isinstance(change, (int, float)) else 0}
    stamp = t.get("last_updated_at")
    when = datetime.fromtimestamp(stamp, MSK) if positive(stamp) else datetime.now(MSK)
    return {"date": when.strftime("%Y-%m-%d"), "source": "coingecko", "rows": rows}


def from_cbr(data):
    val = data.get("Valute") or {}

    def rub(code, field):
        row = val.get(code) or {}
        value, nominal = row.get(field), row.get("Nominal") or 1
        return value / nominal if positive(value) else None

    usd_now, usd_prev = rub("USD", "Value"), rub("USD", "Previous")
    if not usd_now:
        return None
    rows = {"USD": {"price": 1.0, "change": 0}}
    for code in ("EUR", "AED"):
        now_rub, prev_rub = rub(code, "Value"), rub(code, "Previous")
        if not now_rub:
            return None
        now = usd_now / now_rub
        prev = usd_prev / prev_rub if usd_prev and prev_rub else None
        rows[code] = {"price": round(now, 6), "change": round((now / prev - 1) * 100, 3) if prev else 0}
    rows["RUB"] = {"price": round(usd_now, 4), "change": round((usd_now / usd_prev - 1) * 100, 3) if usd_prev else 0}
    return {"date": str(data.get("Date", ""))[:10] or datetime.now(MSK).strftime("%Y-%m-%d"), "source": "cbr", "rows": rows}


def main():
    rates = None
    for url, parse in ((MARKET_URL, from_market), (CBR_URL, from_cbr)):
        try:
            rates = parse(fetch(url))
        except Exception as error:  # сеть, формат — пробуем следующий источник
            print(f"{url}: {error}", file=sys.stderr)
            rates = None
        if rates:
            break
    if not rates:
        print("Нет данных ни из одного источника — rates.json не изменён", file=sys.stderr)
        return 1
    OUT.write_text(json.dumps(rates, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"rates.json обновлён ({rates['source']}, {rates['date']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
