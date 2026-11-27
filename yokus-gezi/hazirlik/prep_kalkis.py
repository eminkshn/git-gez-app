"""Gerçek sefer kalkış saatleri -> kalkis.csv (line_id, day, times)

Kullanım:
    python prep_kalkis.py <diger_klasoru> <iett_klasoru> <iett_stop_times.txt> <lines.csv> -o kalkis.csv

- Raylı sistem, Marmaray, vapur: GTFS'teki her seferin ilk duraktan kalkışı; sıklıkla tanımlı seferler
  (frequencies.csv, ör. Marmaray) start–end aralığında headway adımlarıyla açılır.
- İETT otobüs/metrobüs: her seferin ilk duraktan kalkış saati (stop_times'taki ilk geçerli satır).
- Hat kimlikleri veri_hazirlama.py ile aynıdır (R<route>_<yön>, B<route>); lines.csv'de olmayan hatlar atlanır.
- times: o gün tipindeki kalkışlar, gece yarısından itibaren dakika (24:00 sonrası seferler 1440'ı geçebilir).
Bir duraktan geçiş saati = kalkış + ilk duraktan o durağa yolculuk süresi (uygulamada hesaplanır).
"""
import argparse, csv
from collections import Counter, defaultdict
import numpy as np
import pandas as pd


def tsec(s):
    if not isinstance(s, str) or not s:
        return np.nan
    h, m, x = s.split(":")
    return int(h) * 3600 + int(m) * 60 + int(x)


ap = argparse.ArgumentParser()
ap.add_argument("diger"); ap.add_argument("iett"); ap.add_argument("iett_st"); ap.add_argument("lines")
ap.add_argument("-o", "--out", default="kalkis.csv")
a = ap.parse_args()

hatlar = set(pd.read_csv(a.lines, dtype=str).line_id)
kalkis = defaultdict(list)                               # (lid, gün) -> [dakika]

# ---------------- raylı + vapur (veri_hazirlama.py ile aynı seçim)
r = pd.read_csv(f"{a.diger}/routes.csv", encoding="cp1254", dtype=str)
t = pd.read_csv(f"{a.diger}/trips.csv", encoding="cp1254", dtype=str)
st = pd.read_csv(f"{a.diger}/stop_times.csv", encoding="cp1254", dtype=str)
fq = pd.read_csv(f"{a.diger}/frequencies.csv", dtype=str)
cal = pd.read_csv(f"{a.diger}/calendar.csv", dtype=str)
cal = cal[cal.end_date >= "20230101"]
gunler = {c.service_id: {g for g, f in (("hi", c.monday), ("cmt", c.saturday), ("paz", c.sunday)) if f == "1"}
          for c in cal.itertuples()}
t = t[t.route_id.isin(r.route_id)]
st = st[st.trip_id.isin(t.trip_id)].copy()
st["seq"] = st.stop_sequence.astype(int)
st["arr"] = st.arrival_time.map(tsec)
ilk = st.sort_values(["trip_id", "seq"]).groupby("trip_id").arr.first()
fq_win = defaultdict(list)
for f in fq.itertuples():
    fq_win[f.trip_id].append((tsec(f.start_time), tsec(f.end_time), float(f.headway_secs)))
for tr in t.itertuples():
    lid = f"R{tr.route_id}_{tr.direction_id}"
    if lid not in hatlar or tr.trip_id not in ilk.index:
        continue
    if tr.trip_id in fq_win:
        zaman = [x for s, e, hw in fq_win[tr.trip_id] for x in np.arange(s, e, hw)]
    else:
        zaman = [ilk[tr.trip_id]]
    for g in gunler.get(tr.service_id, ()):
        kalkis[(lid, g)] += [z / 60 for z in zaman if np.isfinite(z)]
print("raylı/vapur:", len({k[0] for k in kalkis}), "hat")

# ---------------- İETT
bt = pd.read_csv(f"{a.iett}/trips.csv", sep=";", dtype=str, encoding="utf-8-sig")
IETT_GUN = {"0": "hi", "6": "cmt", "7": "paz"}
bst = pd.read_csv(a.iett_st, dtype=str, usecols=["trip_id", "stop_sequence", "arrival_time"])
bst = bst[bst.arrival_time.notna() & (bst.arrival_time != "")]
bst["seq"] = bst.stop_sequence.astype(int)
bas = bst.sort_values(["trip_id", "seq"]).groupby("trip_id").arrival_time.first().map(tsec)
n0 = len(kalkis)
for tr in bt.itertuples():
    lid, g = f"B{tr.route_id}", IETT_GUN.get(tr.service_id)
    if lid in hatlar and g and tr.trip_id in bas.index and np.isfinite(bas[tr.trip_id]):
        kalkis[(lid, g)].append(bas[tr.trip_id] / 60)
print("İETT:", len({k[0] for k in kalkis if k[0].startswith("B")}), "hat")

with open(a.out, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["line_id", "day", "times"])
    for (lid, g), z in sorted(kalkis.items()):
        w.writerow([lid, g, " ".join(str(int(round(x))) for x in sorted(set(round(x) for x in z)))])
print(f"{a.out}: {len(kalkis):,} satır, {sum(len(v) for v in kalkis.values()):,} kalkış")
