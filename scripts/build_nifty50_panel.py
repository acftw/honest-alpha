"""Build data/nifty50_panel.csv.gz: daily prices for every stock that was in the
NIFTY 50 at any time since 1 April 2016, plus today's members.

Source: the public eod2_data repository (github.com/BennyThadikaran/eod2_data),
which publishes NSE end-of-day data adjusted for splits and bonuses. That
repository deletes delisted and renamed stocks, which is itself a survivorship
trap, so deleted files are recovered from the repository's git history. Every
file is pinned to an exact commit, so this script always rebuilds the same data.

Then demergers and one large rights issue are adjusted using
data/corporate_actions.csv (eod2_data does not adjust them).

Usage:  python scripts/build_nifty50_panel.py      (needs git and internet)
"""

from __future__ import annotations

import io
import subprocess
import sys
import tempfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/BennyThadikaran/eod2_data"
HEAD = "04c645452ff4a214e3666fc265fdc3a56a5831c4"  # 23 Oct 2026
# Files deleted from eod2_data, pinned to the last commit that still had them.
OLD = {
    "tatamotors": "1c9d3c61476c529eaf15ba4aaf064f682d735ca5",  # renamed TMPV, Oct 2025
    "hdfc": "54b463f0d3af4db7ba6d9a64ad00bf86b8d0ce2c",  # merged into HDFC Bank, Jul 2023
    "ltim": "b1ebbd7a6401fb48597c8cf7bb366337abdb23b9",
    "ibulhsgfin": "c56554fe4076d13cc81ca3c36c497e6c70370d6f",  # renamed Sammaan Capital
    "tatamtrdvr": "3566347f512055746bb1526f0bce4635ee1c5d37",  # DVR shares cancelled 2024
    "zomato": "f8b5391bbc7e988e52ad85e1347022c84284d799",  # renamed Eternal, 2025
}
# Index symbol -> list of (file, commit) pieces, joined in order.
SPECIAL = {
    "TATAMOTORS": [("tatamotors", OLD["tatamotors"]), ("tmpv", HEAD)],
    "ZOMATO": [("zomato", OLD["zomato"]), ("eternal", HEAD)],
    "INFRATEL": [("industower", HEAD)],  # Bharti Infratel, renamed Indus Towers
    "HDFC": [("hdfc", OLD["hdfc"])],
    "LTIM": [("ltim", OLD["ltim"])],
    "IBULHSGFIN": [("ibulhsgfin", OLD["ibulhsgfin"])],
    "TATAMTRDVR": [("tatamtrdvr", OLD["tatamtrdvr"])],
}
START = "2014-01-01"  # two years of warm-up before the study starts in April 2016


def all_symbols() -> list[str]:
    cur = set(pd.read_csv(ROOT / "data" / "nifty50_members_2026-09-30.csv").symbol)
    ch = pd.read_csv(ROOT / "data" / "nifty50_changes.csv")
    ever = set(cur)
    for col in ("added", "removed"):
        for cell in ch[col]:
            ever.update(cell.split(";"))
    # Members on 1 April 2016 are reconstructed by walking back from today.
    members = set(cur)
    for _, r in ch.sort_values("effective_date", ascending=False).iterrows():
        members = (members - set(r.added.split(";"))) | set(r.removed.split(";"))
    return sorted(ever | members)


def git(*args, cwd) -> bytes:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True).stdout


def load_piece(clone: Path, name: str, commit: str) -> pd.DataFrame:
    raw = git("show", f"{commit}:daily/{name}.csv", cwd=clone)
    df = pd.read_csv(io.BytesIO(raw), parse_dates=["Date"])
    return df[["Date", "Open", "High", "Low", "Close"]]


def adjust(df: pd.DataFrame, symbol: str, actions: pd.DataFrame) -> pd.DataFrame:
    """Multiply every price before each ex-date by that event's factor."""
    for _, a in actions[actions.symbol == symbol].iterrows():
        before = df.Date < pd.Timestamp(a.ex_date)
        df.loc[before, ["Open", "High", "Low", "Close"]] *= a.factor
    return df


def main() -> int:
    actions = pd.read_csv(ROOT / "data" / "corporate_actions.csv")
    frames = []
    with tempfile.TemporaryDirectory() as tmp:
        clone = Path(tmp) / "eod2_data"
        print("cloning eod2_data history (file contents download on demand)...")
        subprocess.run(["git", "clone", "-q", "--filter=blob:none", "--no-checkout", REPO,
                        str(clone)], check=True)
        for sym in all_symbols():
            pieces = SPECIAL.get(sym, [(sym.lower(), HEAD)])
            df = pd.concat([load_piece(clone, n, c) for n, c in pieces])
            df = df.drop_duplicates("Date", keep="last").sort_values("Date")
            df = df[df.Date >= START].reset_index(drop=True)
            df = adjust(df, sym, actions)
            df.insert(1, "Symbol", sym)
            frames.append(df)
            print(f"  {sym:12s} {df.Date.min().date()} .. {df.Date.max().date()}  {len(df):5d} days")
    panel = pd.concat(frames, ignore_index=True)
    panel[["Open", "High", "Low", "Close"]] = panel[["Open", "High", "Low", "Close"]].round(4)
    out = ROOT / "data" / "nifty50_panel.csv.gz"
    panel.to_csv(out, index=False, date_format="%Y-%m-%d", compression={"method": "gzip", "mtime": 0})
    print(f"wrote {out} ({len(panel):,} rows, {panel.Symbol.nunique()} symbols)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
