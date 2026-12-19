"""Κατεβάζει Nasdaq-100 κεριά 1 λεπτού από το HistData.com (δωρεάν, NSXUSD) και τα γράφει ως κεριά 5′
στη μορφή που διαβάζει το research/prop_bt.py: timestamp(ms UTC),open,high,low,close.
Το HistData δίνει ώρα EST χωρίς θερινή ώρα (σταθερά UTC−5).
Χρήση: python3 research/fetch_nq.py <φάκελος> [από_έτος]
"""
import glob
import io
import os
import sys
import zipfile
from datetime import datetime, timezone

import pandas as pd
from histdata import download_hist_data
from histdata.api import Platform, TimeFrame

PAIR = os.environ.get("PAIR", "nsxusd").lower()
PREFIX = "nq" if PAIR == "nsxusd" else PAIR


def get(year, month=None):
    try:
        return download_hist_data(year=str(year), month=month, pair=PAIR,
                                  platform=Platform.GENERIC_ASCII, time_frame=TimeFrame.ONE_MINUTE)
    except Exception as e:
        print("σφάλμα", year, month, e)
        return None


def to_m5(zips, out):
    frames = []
    for z in zips:
        with zipfile.ZipFile(z) as zf:
            for n in zf.namelist():
                if n.lower().endswith(".csv"):
                    df = pd.read_csv(io.BytesIO(zf.read(n)), sep=";", header=None,
                                     names=["t", "open", "high", "low", "close", "v"])
                    frames.append(df)
    if not frames:
        return 0
    df = pd.concat(frames)
    idx = pd.to_datetime(df["t"], format="%Y%m%d %H%M%S") + pd.Timedelta(hours=5)   # EST → UTC
    df.index = idx.dt.tz_localize("UTC")
    m5 = df[["open", "high", "low", "close"]].resample("5min", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    m5.insert(0, "timestamp", (m5.index - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta(milliseconds=1))
    m5.to_csv(out, index=False)
    return len(m5)


def main(d, start):
    os.makedirs(d, exist_ok=True)
    os.chdir(d)
    now = datetime.now(timezone.utc)
    for y in range(start, now.year + 1):
        if y < now.year:
            zs = [get(y)]
        else:
            zs = [get(y, m) for m in range(1, now.month + 1)]
        zs = [z for z in zs if z and os.path.exists(z)]
        n = to_m5(zs, f"{PREFIX}_m5_{y}.csv")
        print(y, "κεριά 5′:", n)
        for z in zs:
            os.remove(z)


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 2012)
