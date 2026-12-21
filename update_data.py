"""Fetch prices and write data.json. Runs daily on GitHub."""
import io, json, datetime as dt
import pandas as pd, requests, yfinance as yf

START = "2019-12-20"
today = dt.datetime.now(dt.timezone.utc).date()

def house_prices():
    base = "https://publicdata.landregistry.gov.uk/market-trend-data/house-price-index-data/"
    month = pd.Timestamp(today).replace(day=1)
    for back in range(1, 8):  # newest release first
        stamp = (month - pd.DateOffset(months=back)).strftime("%Y-%m")
        for name in ("UK-HPI-full-file", "Average-price-seasonally-adjusted", "Average-prices"):
            r = requests.get(f"{base}{name}-{stamp}.csv", timeout=120)
            if not r.ok:
                continue
            df = pd.read_csv(io.BytesIO(r.content))
            df.columns = [c.lower().replace("_", "") for c in df.columns]
            price = next((c for c in ("averageprice", "averagepricesa") if c in df), None)
            if price is None or "areacode" not in df:
                print("Unexpected columns in", name, list(df.columns))
                continue
            df = df[df["areacode"] == "E92000001"]  # England
            iso = df["date"].astype(str).str.match(r"\d{4}-").all()
            dates = pd.to_datetime(df["date"], format="%Y-%m-%d" if iso else "%d/%m/%Y")
            s = pd.Series(df[price].values, index=dates).dropna().sort_index()
            if len(s) and s.index[0] <= pd.Timestamp("2020-01-01"):
                print("House prices from", name, stamp)
                return s["2020-01-01":]
    raise SystemExit("Could not find house price data")

def market_prices():
    tickers = ["VWRP.L", "GC=F", "GBPUSD=X", "BTC-GBP"]
    close = yf.download(tickers, start=START, auto_adjust=True)["Close"]
    close.index = pd.to_datetime(close.index).tz_localize(None)
    close = close[close.index < pd.Timestamp(today)]  # finished days only
    missing = [t for t in tickers if close[t].dropna().empty]
    if missing:
        raise SystemExit(f"No data for {missing}")
    close = close.ffill()
    return {
        "VWRP": close["VWRP.L"],
        "Gold (£)": close["GC=F"] / close["GBPUSD=X"],
        "Pound vs dollar": close["GBPUSD=X"],
        "Bitcoin (£)": close["BTC-GBP"],
    }

def bank_rate():
    r = requests.get(
        "https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp",
        params={"csv.x": "yes", "Datefrom": "01/Dec/2019", "Dateto": "now",
                "SeriesCodes": "IUDBEDR", "CSVF": "TN", "UsingCodes": "Y",
                "VPD": "Y", "VFD": "N"},
        headers={"User-Agent": "Mozilla/5.0"}, timeout=120)
    r.raise_for_status()
    if not r.text.startswith("DATE"):
        raise SystemExit("Bank of England did not return the rate data")
    df = pd.read_csv(io.StringIO(r.text))
    dates = pd.to_datetime(df["DATE"], format="%d %b %Y")
    return pd.Series(df["IUDBEDR"].values, index=dates).sort_index()

def pack(s):
    s = s.dropna()
    return {"dates": [d.strftime("%Y-%m-%d") for d in s.index],
            "values": [round(float(v), 5) for v in s]}

series = {"England house price": house_prices(), **market_prices(), "Bank Rate": bank_rate()}
with open("data.json", "w") as f:
    json.dump({"updated": str(today), "series": {k: pack(v) for k, v in series.items()}}, f)
print("Saved data.json")
