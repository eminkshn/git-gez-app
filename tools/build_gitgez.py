"""gitgez/gitgez.ipynb defterini üretir (nihai sürüm). Kullanım: python tools/build_gitgez.py gitgez/gitgez.ipynb"""
import sys
import nbformat

C = []
def md(s): C.append(("md", s.strip("\n")))
def py(s): C.append(("py", s.strip("\n")))

md(r'''
# GitGez — İstanbul rota ve gezi planlayıcı
Algoritmalar dersi grup projesi · Muhammed Emin Küçükşahin, Emir Yılmaz, Fatih Mehmet Miçillioğlu

| Sekme | Ne yapar | Algoritma |
|---|---|---|
| **Rota** | A → B en iyi rota + en fazla 2 alternatif; istenirse ara duraklar | Dijkstra + Min-Heap; ara durak sırası: Held-Karp (dinamik programlama) |
| **Keşfet** | 🚻 en yakın tuvaletler · ⛰️ yokuşlu sokaklar · 🧳 gezi planı (beta) | heapq.nsmallest · eğim sınıfları · backtracking + dal budama |

- Yürüyüş gerçek sokaklardan ve **yokuşa göre** (Tobler). İstenirse **yürüyüş kuralı**: dik yokuş yok ya da ♿ engelsiz.
- Seçilen saatin **hava durumu** (Open-Meteo) ve **trafiği** (İBB, Ocak 2025) süreleri etkiler.
- Durakta **kalkış saatleri** gerçek tarifeden (GTFS) hesaplanır.

**Colab:** bu defter + `gitgez_veri.zip` (açmadan) → *Çalışma zamanı → Tümünü çalıştır*. Testler en sondaki ayrı hücrededir.
''')

py(r'''
# Gerekli kütüphane (Colab'da numpy, scipy, requests zaten var)
%pip install -q "gradio>=6,<7"
''')

md("## 1. Veri ve ayarlar")
py(r'''
import os, glob, zipfile

DATA_DIR = "gitgez_veri"                                  # zip buraya açılır
GEREKLI = {"stops.csv", "lines.csv", "line_stops.csv", "line_hours.csv", "tuvaletler.csv",
           "sokak.npz", "yurume.npz", "gezi_yerleri.csv"}
ARANACAK = [".", "..", "../yokus-gezi", "/content", "/content/drive/MyDrive"]

def veri_zipi_bul():
    """Adına değil İÇERİĞİNE bakar: gerekli dosyaların hepsi olan en yeni zip."""
    adaylar = {os.path.abspath(z) for d in ARANACAK if os.path.isdir(d) for z in glob.glob(f"{d}/*.zip")}
    for z in sorted(adaylar, key=os.path.getmtime, reverse=True):
        try:
            with zipfile.ZipFile(z) as f:
                if GEREKLI <= {os.path.basename(n) for n in f.namelist()}:
                    return z
        except zipfile.BadZipFile:
            pass
    return None

veri_zip = veri_zipi_bul()
if veri_zip is None:
    try:
        from google.colab import files
        print("gitgez_veri.zip dosyasını seçin (~55 MB)")
        files.upload()
        veri_zip = veri_zipi_bul()
    except ImportError:
        pass
if veri_zip is None:
    raise FileNotFoundError("gitgez_veri.zip bulunamadı: bu defterle aynı klasöre koyun.")
os.makedirs(DATA_DIR, exist_ok=True)
with zipfile.ZipFile(veri_zip) as f:
    for n in f.namelist():
        if not n.endswith("/"):
            with open(os.path.join(DATA_DIR, os.path.basename(n)), "wb") as out:
                out.write(f.read(n))
print("Veri:", veri_zip)
''')

py(r'''
# ---- Ayarlar (dakika ya da metre) ----
WALK_MAX_M     = 2000   # başlangıç/varışta en fazla bu kadar uzaktaki duraklara bakılır (kuş uçuşu)
WALK_M_PER_MIN = 75     # düz yolda yürüme hızı ≈ 4,5 km/sa (yokuşta Tobler fonksiyonuyla yavaşlar)
WALK_LIMIT_DK  = 27     # başlangıç/varışta en fazla bu kadar dakika yürünür
BOARD_PENALTY  = 2      # her binişte +2 dk "aktarma zahmeti": aynı sürede az aktarmalı rota kazansın
WALK_WEIGHT    = 4      # "Az yürüme" önceliğinde 1 dk yürüme = 4 dk araçta oturmak kadar "maliyetli"
MAX_WAIT       = 30     # çok seyrek hatlarda ortalama bekleme en fazla 30 dk sayılır
PLACE_RADIUS_M = 800    # aynı adlı duraklardan birbirine 800 m'den yakın olanlar "aynı yer"
ALT_MAKS       = 2      # en iyi rotaya ek olarak en fazla 2 alternatif
ALT_PAY        = 30     # alternatif en iyisinden en fazla 30 dk uzun olabilir
MAKS_ARA       = 4      # en fazla 4 ara durak
AYNI_YER_M     = 50     # iki nokta bundan yakınsa "aynı yer"
ISTANBUL       = (40.75, 41.60, 27.95, 29.95)   # enlem/boylam kutusu: dışı için rota aranmaz
# Yürüyüş KURALI (kesin): kurala uymayan sokak hiç kullanılmaz. Öncelik (sıralama) bundan ayrıdır.
KURALLAR = {"normal": "Kural yok", "kacin": "Dik yokuş yok (%18 üstü)", "engel": "♿ Engelsiz (%8 üstü ve merdiven yok)"}

def istanbulda(lat, lon):
    return ISTANBUL[0] <= lat <= ISTANBUL[1] and ISTANBUL[2] <= lon <= ISTANBUL[3]
''')

py(r'''
import csv, math, re
from collections import defaultdict

def load_network(folder):
    """Duraklar, hatlar, hat durak dizileri ve saatlik sefer sayıları (İBB GTFS'ten hazırlandı)."""
    stops, lines, line_stops, hours = {}, {}, defaultdict(list), {}
    with open(f"{folder}/stops.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            stops[r["stop_id"]] = {"name": r["name"], "lat": float(r["lat"]), "lon": float(r["lon"])}
    with open(f"{folder}/lines.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            lines[r["line_id"]] = {"short": r["short_name"], "mode": r["mode"]}
    with open(f"{folder}/line_stops.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):     # min_from_prev: önceki duraktan bu durağa yolculuk dakikası
            line_stops[r["line_id"]].append((int(r["seq"]), r["stop_id"], float(r["min_from_prev"])))
    with open(f"{folder}/line_hours.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):     # her hat, gün tipi ve saat için kalkış sayısı
            hours.setdefault((r["line_id"], r["day"]), [0.0] * 24)[int(r["hour"])] = float(r["departures"])
    for lid in line_stops:
        line_stops[lid].sort()
    return stops, lines, dict(line_stops), hours

stops, lines, line_stops, hours = load_network(DATA_DIR)

# Gerçek kalkış saatleri (ilk duraktan, dakika): GTFS'ten prep_kalkis.py ile. Yoksa uygulama ortalama beklemeyle çalışır.
KALKIS = {}
if os.path.exists(f"{DATA_DIR}/kalkis.csv"):
    with open(f"{DATA_DIR}/kalkis.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            KALKIS[(r["line_id"], r["day"])] = sorted(int(x) % 1440 for x in r["times"].split())

# Aynı durakları aynı sırayla izleyen hatlar (ör. 34A / 34AS) tek "desen" sayılır: grafa bir kez girer.
def hat_desenleri():
    by_seq = defaultdict(list)
    for lid, seq in line_stops.items():
        by_seq[(lines[lid]["mode"], tuple(s for _, s, _ in seq))].append(lid)
    temsil, uyeler = {}, {}
    for lids in by_seq.values():
        lids.sort(key=lambda l: (-sum(sum(hours.get((l, g), [0])) for g in ("hi", "cmt", "paz")), lines[l]["short"]))
        uyeler[lids[0]] = lids
        for l in lids:
            temsil[l] = lids[0]
    return temsil, uyeler

TEMSIL, UYELER = hat_desenleri()
print(f"{len(stops):,} durak, {len(lines):,} hat -> {len(UYELER):,} desen · gerçek kalkış saati olan hat: "
      f"{len({k[0] for k in KALKIS}):,}")
''')

md("## 2. Durak adı arama (hash tablosu)")
py(r'''
import unicodedata, difflib

TR_MAP = str.maketrans("çğıöşüÇĞİÖŞÜâîû", "cgiosuCGIOSUaiu")

def normalize(text):
    """'KADIKÖY İskele' -> 'kadikoy iskele'"""
    text = unicodedata.normalize("NFKD", text.translate(TR_MAP).lower()).encode("ascii", "ignore").decode()
    return " ".join("".join(c if c.isalnum() else " " for c in text).split())

def haversine_m(lat1, lon1, lat2, lon2):
    """İki koordinat arası kuş uçuşu mesafe (metre)"""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(a))

class StopIndex:
    """Hash tablosu (dict): normalize ad -> durak listesi. Tam ad araması O(1)."""
    def __init__(self, stops):
        self.by_name = defaultdict(list)
        self.by_word = defaultdict(set)
        for sid, s in stops.items():
            n = normalize(s["name"])
            self.by_name[n].append(sid)
            for w in n.split():
                self.by_word[w].add(n)

    def search(self, query):
        """Sıralı ad listesi: tam eşleşme > bununla başlayan > kelimeleri eşleşen > içinde geçen."""
        q = normalize(query)
        if not q:
            return []
        words = q.split()
        aday = None
        for w in words:
            hit = {n for k, ns in self.by_word.items() if k.startswith(w) for n in ns}
            aday = hit if aday is None else aday & hit
        aday = set(aday or ())
        if len(q) >= 3:
            aday |= {n for n in self.by_name if q in n}
        return sorted(aday, key=lambda n: (0 if n == q else 1 if n.startswith(q) else 2, -len(self.by_name[n]), len(n)))

    def suggest(self, query, n=3):
        """Yazım hatası toleransı: 'üsküdr' -> 'uskudar'"""
        return difflib.get_close_matches(normalize(query), self.by_name.keys(), n=n, cutoff=0.6)

index = StopIndex(stops)
''')

md(r'''
## 3. Sokaklar, yokuşlar ve yürüyüş kuralları
Sokak ağı (OpenStreetMap): 462 bin kavşak, 1,28 milyon yönlü sokak parçası. Yürüme süresi **Tobler fonksiyonuyla** eğime göre.
**Yürüyüş kuralı kesindir:** "Dik yokuş yok" kuralında %18'den dik yokuş yukarı sokaklar, "Engelsiz"de %8'den dik sokaklar ve
merdivenler grafta **hiç yoktur**. Kurala uyan yol yoksa rota bulunmaz.
''')
py(r'''
import numpy as np
from scipy import sparse
from scipy.sparse.csgraph import dijkstra as sp_dijkstra, connected_components
from scipy.spatial import cKDTree

KX, KY = 111_320 * math.cos(math.radians(41.0)), 110_950        # derece -> metre (İstanbul için)

_s = np.load(f"{DATA_DIR}/sokak.npz")
N_LAT, N_LON = _s["node_lat"].astype(float), _s["node_lon"].astype(float)   # kavşaklar
N_X, N_Y = N_LON * KX, N_LAT * KY
E_PTR, E_TO, E_GID = _s["indptr"].astype(np.int64), _s["to"].astype(np.int64), _s["gid"].astype(np.int64)
E_FROM = np.repeat(np.arange(len(N_LAT)), np.diff(E_PTR))
E_T = _s["t_norm"]                                               # yürüme süresi (dk, eğime göre)
E_W = {"normal": E_T,                                            # kurala göre ağırlık: kural dışı = sonsuz
       "kacin": np.where(np.isfinite(_s["c_kacin"]), E_T, np.inf),
       "engel": _s["c_engel"]}
E_CLIMB = _s["climb"] / 10                                       # bu yönde tırmanış (m)
G_PTR, G_LAT, G_LON, G_LEN = _s["g_ptr"], _s["g_lat"], _s["g_lon"], _s["g_len"]   # sokak geometrisi
G_GRADE, G_GMAX, G_NAME, SOKAK_ADI = _s["g_grade"], _s["g_gmax"], _s["g_name"], _s["names"]   # eğim, ad
STOP_IDS = _s["stop_ids"].tolist()
STOP_NODE = dict(zip(STOP_IDS, _s["stop_node"].tolist()))
STOP_SNAP = dict(zip(STOP_IDS, _s["stop_snap"].tolist()))
_, _lab = connected_components(sparse.csr_matrix((np.ones(len(E_TO)), (E_FROM, E_TO)),
                                                 shape=(len(N_LAT),) * 2), directed=False)
NODE_ANA = np.nonzero(np.bincount(_lab)[_lab] >= 1000)[0]        # sadece ana sokak ağı (kopuk parçalar hariç)
NODE_TREE = cKDTree(np.c_[N_X[NODE_ANA], N_Y[NODE_ANA]])

class Yurume:
    """Durak -> durak yürüme bağlantıları (önceden sokak ağında Dijkstra ile bulundu), kurala göre.
    Dijkstra 'walks.get(durak)' ile ister. Kötü havada süreler KOSUL['K'] ile çarpılır."""
    SINIR = {"normal": 999, "kacin": 18, "engel": 8}        # kural: bağlantıdaki en dik yokuş en fazla (%)
    def __init__(self, z, kural):
        self.ptr, self.to = z[f"{kural}_ptr"], z[f"{kural}_to"]
        self.tmin = z[f"{kural}_tmin"].astype(np.float32)       # gerçek yürüme süresi
        self.uygun = z[f"{kural}_maxup"] <= self.SINIR[kural]   # önceden hesaplanmış bağlantıların ~%0,2'si kuralı
        self.idx = {sid: i for i, sid in enumerate(STOP_IDS)}   # aşıyor (durak-sokak bağlantısı): kesin kural için elenir
        self.cache = {}
    def get(self, sid, default=()):
        k = KOSUL["K"]
        if (sid, k) not in self.cache:
            i = self.idx.get(sid)
            if i is None:
                return default
            a, b = int(self.ptr[i]), int(self.ptr[i + 1])
            self.cache[(sid, k)] = [(STOP_IDS[t], c * k, "walk", None) for t, c, u in
                                    zip(self.to[a:b].tolist(), self.tmin[a:b].tolist(), self.uygun[a:b].tolist()) if u]
        return self.cache[(sid, k)]

_yz = np.load(f"{DATA_DIR}/yurume.npz")
WALKS = {k: Yurume(_yz, k) for k in KURALLAR}
for k, w in WALKS.items():
    print(f"{KURALLAR[k]:<40} {int(w.uygun.sum()):>9,} durak→durak yürüme bağlantısı")
''')

py(r'''
def _altgraf(x0, x1, y0, y1, kural="normal"):
    """Kutudaki sokakların alt grafı (scipy seyrek matris). Bütün şehir yerine sadece çevre aranır."""
    sel = np.nonzero((N_X >= x0) & (N_X <= x1) & (N_Y >= y0) & (N_Y <= y1))[0]
    loc = np.full(len(N_X), -1); loc[sel] = np.arange(len(sel))
    w = E_W[kural]
    ei = np.nonzero((loc[E_FROM] >= 0) & (loc[E_TO] >= 0) & np.isfinite(w))[0]
    ru, rv, rw = loc[E_FROM[ei]], loc[E_TO[ei]], w[ei] + 1e-6
    o = np.lexsort((rw, rv, ru)); ru, rv, rw, ei = ru[o], rv[o], rw[o], ei[o]
    ilk = np.r_[True, (ru[1:] != ru[:-1]) | (rv[1:] != rv[:-1])]     # iki kavşak arası birden çok yol: en kısası
    n = len(sel)
    A = sparse.csr_matrix((rw[ilk], (ru[ilk], rv[ilk])), shape=(n, n))
    EID = sparse.csr_matrix((ei[ilk] + 1, (ru[ilk], rv[ilk])), shape=(n, n))
    return A, EID, loc

def yakin_dugumler(lat, lon, k=4, r=250):
    d, i = NODE_TREE.query([lon * KX, lat * KY], k=k, distance_upper_bound=r)
    out = [(int(NODE_ANA[n]), float(dd)) for dd, n in zip(np.atleast_1d(d), np.atleast_1d(i)) if np.isfinite(dd)]
    if not out:
        dd, n = NODE_TREE.query([lon * KX, lat * KY])
        out = [(int(NODE_ANA[n]), float(dd))]
    return out

def _kaynakli_dijkstra(A, starts, limit, ters=False):
    """scipy Dijkstra'ya birden çok başlangıç: sanal bir 'süper kaynak' düğümünden her başlangıca bir kenar."""
    n = A.shape[0]
    if ters:
        A = A.T.tocsr()
    row = sparse.csr_matrix(([c + 1e-6 for c in starts.values()], ([0] * len(starts), list(starts))), shape=(1, n))
    B = sparse.hstack([sparse.vstack([A, row]), sparse.csr_matrix((n + 1, 1))], format="csr")
    dist, pred = sp_dijkstra(B, directed=True, indices=n, limit=limit, return_predecessors=True)
    return dist[:n], pred[:n], n

def nokta_erisim(lat, lon, yon="cikis", kural="normal"):
    """Bir noktadan (çıkış) ya da noktaya (varış) sokaklardan yürüyerek ulaşılan duraklar: {durak: dk}"""
    r = WALK_MAX_M + 400
    x, y = lon * KX, lat * KY
    A, _, loc = _altgraf(x - r, x + r, y - r, y + r, kural)
    starts = {}
    for n, d in yakin_dugumler(lat, lon):
        if loc[n] >= 0:
            starts[loc[n]] = min(starts.get(loc[n], 1e9), d / WALK_M_PER_MIN)
    if not starts:
        return {}
    dist, _, _ = _kaynakli_dijkstra(A, starts, WALK_LIMIT_DK, ters=(yon == "varis"))
    out = {}
    for sid in grid.near(lat, lon):
        n = STOP_NODE.get(sid)
        if n is not None and loc[n] >= 0 and np.isfinite(dist[loc[n]]):
            c = float(dist[loc[n]]) + STOP_SNAP[sid] / WALK_M_PER_MIN
            if c <= WALK_LIMIT_DK:
                out[sid] = c * KOSUL["K"]
    return out

_yol_cache = {}
def yol_bul(lat1, lon1, lat2, lon2, kural="normal"):
    """İki nokta arası sokaklardan yürüyüş: {coords, tmin (dk), len (m), climb (m), yedek}.
    Kurala uyan sokak yolu bulunamazsa kuş uçuşu × 1,3 tahmin edilir (yedek=True)."""
    key = (round(lat1, 6), round(lon1, 6), round(lat2, 6), round(lon2, 6), kural)
    if key not in _yol_cache:
        crow = haversine_m(lat1, lon1, lat2, lon2)
        m = max(500, 0.6 * crow)
        x0, x1 = sorted((lon1 * KX, lon2 * KX)); y0, y1 = sorted((lat1 * KY, lat2 * KY))
        A, EID, loc = _altgraf(x0 - m, x1 + m, y0 - m, y1 + m, kural)
        starts = {loc[n]: d / WALK_M_PER_MIN for n, d in yakin_dugumler(lat1, lon1) if loc[n] >= 0}
        sonuc = None
        if starts:
            dist, pred, N = _kaynakli_dijkstra(A, starts, np.inf)
            best = min(((float(dist[loc[n]]) + d / WALK_M_PER_MIN, n) for n, d in yakin_dugumler(lat2, lon2)
                        if loc[n] >= 0 and np.isfinite(dist[loc[n]])), default=None)
            if best is not None:
                eids, cur = [], loc[best[1]]             # yolu sondan başa geri kur
                while 0 <= cur != N and 0 <= pred[cur] != N:
                    eids.append(int(EID[pred[cur], cur]) - 1)
                    cur = pred[cur]
                sonuc = _yol_ozet(eids[::-1], lat1, lon1, lat2, lon2)
        if sonuc is None:
            sonuc = {"coords": [(lat1, lon1), (lat2, lon2)], "tmin": crow * 1.3 / WALK_M_PER_MIN,
                     "len": crow * 1.3, "climb": 0.0, "yedek": True}
        _yol_cache[key] = sonuc
    s = _yol_cache[key]
    return dict(s, tmin=s["tmin"] * KOSUL["K"])         # hava çarpanı (önbellek değişmez)

def _yol_ozet(eids, lat1, lon1, lat2, lon2):
    coords, tmin, length, climb = [(lat1, lon1)], 0.0, 0.0, 0.0
    for e in eids:
        g = int(E_GID[e]); ileri = g >= 0; g = g if ileri else -g - 1
        a, b = int(G_PTR[g]), int(G_PTR[g + 1])
        pts = list(zip(G_LAT[a:b].astype(float).tolist(), G_LON[a:b].astype(float).tolist()))
        coords.extend(pts if ileri else pts[::-1])
        tmin += float(E_T[e]); length += float(G_LEN[g]); climb += float(E_CLIMB[e])
    coords.append((lat2, lon2))
    uc = haversine_m(*coords[0], *coords[1]) + haversine_m(*coords[-2], *coords[-1])
    return {"coords": coords, "tmin": tmin + uc / WALK_M_PER_MIN, "len": length + uc, "climb": climb, "yedek": False}

class Grid:
    """Izgara hash'i: şehir 2 km'lik karelere bölünür (kare -> duraklar). Yakın duraklar = 9 kare."""
    def __init__(self, stops, cell_m=WALK_MAX_M):
        self.dlat = cell_m / 111_320
        self.dlon = cell_m / (111_320 * math.cos(math.radians(41.0)))
        self.cells = defaultdict(list)
        for sid, s in stops.items():
            self.cells[self.key(s["lat"], s["lon"])].append(sid)
    def key(self, lat, lon):
        return int(lat / self.dlat), int(lon / self.dlon)
    def near(self, lat, lon):
        i, j = self.key(lat, lon)
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                yield from self.cells.get((i + di, j + dj), ())

grid = Grid(stops)
''')

md(r'''
## 4. Hava durumu ve trafik
- **Hava:** Open-Meteo saatlik tahmini. Yağmur → yürüme × 1,15; kar → × 1,5; rüzgâr hamlesi ≥ 70 km/sa → vapur kullanılmaz.
- **Trafik:** `trafik.csv` (İBB saatlik trafik yoğunluğu, Ocak 2025): bölge + gün + saat → otobüs süresi çarpanı (0,7–2,0).
- Maliyetler büyür ama **asla negatif olmaz** → Dijkstra hâlâ doğru sonuç verir.
''')
py(r'''
import requests, time
from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=3))
YURUME_K = {"acik": 1.0, "yagmur": 1.15, "kar": 1.5}
WMO = [(0, "☀️", "Açık"), (2, "⛅", "Parçalı bulutlu"), (3, "☁️", "Kapalı"), (48, "🌫", "Sisli"), (57, "🌦", "Çisenti"),
       (67, "🌧", "Yağmurlu"), (77, "❄️", "Karlı"), (82, "🌧", "Sağanak"), (86, "🌨", "Kar sağanağı"), (99, "⛈", "Fırtınalı")]
KOSUL = {"sinif": "acik", "K": 1.0, "vapur_kapali": False, "trafik": False, "etiket": "", "uyari": ""}

def gun_tipi(wd):
    """haftanın günü (0 = pazartesi) -> tarife tipi"""
    return "paz" if wd == 6 else "cmt" if wd == 5 else "hi"

_hava_cache = {}
def hava_tahmini(tarih):
    """Open-Meteo'dan o günün 24 saatlik değerleri ya da None. Başarısız istek 10 dk sonra yeniden denenir."""
    c = _hava_cache.get(tarih)
    if c and (c[1] is not None or time.time() - c[0] < 600):
        return c[1]
    sonuc = None
    try:
        r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=4, params={
            "latitude": 41.015, "longitude": 28.98, "timezone": "Europe/Istanbul",
            "hourly": "temperature_2m,apparent_temperature,precipitation,snowfall,weather_code,wind_gusts_10m",
            "start_date": tarih.isoformat(), "end_date": tarih.isoformat()})
        r.raise_for_status()
        h = r.json()["hourly"]
        if len(h.get("time", [])) == 24:
            sonuc = {k: v for k, v in h.items() if k != "time"}
    except Exception:
        pass
    _hava_cache[tarih] = (time.time(), sonuc)
    return sonuc

def kosul_ayarla(gun, saat, hava="oto", trafik=True):
    """Aramadan önce hava ve trafik durumunu KOSUL'a yazar. hava: 'oto' (tahmin) ya da elle seçilen."""
    global KOSUL
    sinif, firtina, etiket, uyari = ("acik" if hava in ("oto", "firtina") else hava), hava == "firtina", "", ""
    if hava == "oto":
        bugun = datetime.now(IST).date()
        tarih = next(bugun + timedelta(days=k) for k in range(7) if gun_tipi((bugun + timedelta(days=k)).weekday()) == gun)
        v = hava_tahmini(tarih)
        if v:
            g = {k: (v[k][saat] or 0) for k in v}
            sinif = "kar" if g["snowfall"] > 0 else "yagmur" if g["precipitation"] >= 0.5 else "acik"
            firtina = g["wind_gusts_10m"] >= 70
            ikon, ad = next(((i, a) for k, i, a in WMO if g["weather_code"] <= k), ("", ""))
            etiket = f"{ikon} {ad} · {g['temperature_2m']:.0f} °C"
            if g["apparent_temperature"] >= 32:
                uyari = f"Hissedilen {g['apparent_temperature']:.0f} °C: gölgeli, kısa yürüyüş"
            elif g["apparent_temperature"] <= 0:
                uyari = f"Hissedilen {g['apparent_temperature']:.0f} °C: zeminde buzlanma olabilir"
        else:
            etiket = "Hava bilgisi yok"
    else:
        etiket = {"acik": "☀️ Açık", "yagmur": "🌧 Yağmurlu", "kar": "❄️ Karlı", "firtina": "🌬 Fırtınalı"}[hava] + " (seçilen)"
    if sinif != "acik":
        uyari = f"{'Yağmur' if sinif == 'yagmur' else 'Kar'}: yürüme süreleri %{(YURUME_K[sinif] - 1) * 100:.0f} uzun"
    if firtina:
        uyari = "Fırtına: vapurlar kullanılmıyor"
    KOSUL = {"sinif": sinif, "K": YURUME_K[sinif], "vapur_kapali": firtina, "trafik": bool(trafik and TRAFIK),
             "etiket": etiket, "uyari": uyari}
    return KOSUL

_B32 = "0123456789bcdefghjkmnpqrstuvwxyz"
def geohash(lat, lon, n=6):
    """Koordinatı ~1 km'lik bölge koduna çevirir: boylam ve enlemi sırayla ikiye böler (İBB trafik verisi bunu kullanır)."""
    la, lo, out, bits, ch, cift = [-90.0, 90.0], [-180.0, 180.0], "", 0, 0, True
    while len(out) < n:
        aralik, v = (lo, lon) if cift else (la, lat)
        orta = (aralik[0] + aralik[1]) / 2
        ch = ch * 2 + (v >= orta)
        aralik[0 if v >= orta else 1] = orta
        cift, bits = not cift, bits + 1
        if bits == 5:
            out += _B32[ch]; bits, ch = 0, 0
    return out

TRAFIK, _sehir = {}, defaultdict(list)
if os.path.exists(f"{DATA_DIR}/trafik.csv"):
    with open(f"{DATA_DIR}/trafik.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            TRAFIK[(r["geohash"], r["gun"], int(r["saat"]))] = float(r["carpan"])
            _sehir[(r["gun"], int(r["saat"]))].append(float(r["carpan"]))
TRAFIK_SEHIR = {k: float(np.median(v)) for k, v in _sehir.items()}

_gh = {}
def trafik_carpani(lid, i, gun, saat):
    """Otobüs hattının i -> i+1 durak arası için çarpan (metro, metrobüs, vapur: 1)."""
    if lines[lid]["mode"] != "Otobüs" or not TRAFIK:
        return 1.0
    if (lid, i) not in _gh:
        a, b = stops[line_stops[lid][i][1]], stops[line_stops[lid][i + 1][1]]
        _gh[(lid, i)] = geohash((a["lat"] + b["lat"]) / 2, (a["lon"] + b["lon"]) / 2)
    k = TRAFIK.get((_gh[(lid, i)], gun, saat), TRAFIK_SEHIR.get((gun, saat), 1.0))
    return min(max(k, 0.7), 2.0)

kosul_ayarla("hi", 8, "acik", trafik=False)
print(f"Trafik tablosu: {len(TRAFIK):,} kayıt" if TRAFIK else "trafik.csv yok: otobüslerde sabit hız")
''')

md(r'''
## 5. Graf (seçilen gün ve saate göre)
Düğümler: **durak** ("durakta bekliyorum") ve **(hat, i)** ("bu hattın i. durağında araçtayım").
Kenarlar: **board** (bin: ortalama bekleme + 2 dk), **ride** (yolculuk, trafikle), **alight** (in, 0 dk), **walk** (yürüme).
O saatte seferi olmayan hat grafa girmez; fırtınada vapur girmez.
''')
py(r'''
def wait_at(lid, gun, saat):
    """Desenin o saatteki ortalama beklemesi (dk) = sefer aralığının yarısı, ya da None (çalışmıyor)."""
    n = onceki = 0.0
    for m in UYELER.get(TEMSIL.get(lid, lid), [lid]):
        h = hours.get((m, gun))
        if h:
            n += h[saat]; onceki += h[saat - 1]
    if n == 0 and onceki == 0:
        return None
    n = n or 1
    return min(max(60 / n / 2, 1.0), MAX_WAIT)

def ride_dk(lid, i, gun, saat):
    """Hattın i -> i+1 yolculuk süresi (otobüste trafik çarpanıyla)."""
    return line_stops[lid][i + 1][2] * (trafik_carpani(lid, i, gun, saat) if KOSUL["trafik"] else 1.0)

def build_graph(gun, saat):
    adj = defaultdict(list)                              # komşuluk listesi: düğüm -> [(komşu, dk, tür, hat)]
    aktif = 0
    for lid in UYELER:
        if KOSUL["vapur_kapali"] and lines[lid]["mode"] == "Vapur":
            continue
        wait = wait_at(lid, gun, saat)
        if wait is None:
            continue
        aktif += len(UYELER[lid])
        seq = line_stops[lid]
        for i, (_, sid, _) in enumerate(seq):
            node = (lid, i)
            adj[sid].append((node, wait + BOARD_PENALTY, "board", lid))
            adj[node].append((sid, 0.0, "alight", lid))
            if i + 1 < len(seq):
                adj[node].append(((lid, i + 1), ride_dk(lid, i, gun, saat), "ride", lid))
    return dict(adj), aktif

_graph_cache = {}
def get_graph(gun, saat):
    """Her (gün, saat, fırtına, trafik) için graf bir kez kurulur, sonra önbellekten gelir."""
    k = (gun, saat, KOSUL["vapur_kapali"], KOSUL["trafik"])
    if k not in _graph_cache:
        _graph_cache[k] = build_graph(gun, saat)
    return _graph_cache[k]

desen_at = defaultdict(set)
for lid in UYELER:
    for _, sid, _ in line_stops[lid]:
        desen_at[sid].add(lid)

def esdeger_desenler(lid, i, j):
    """Bir yolculuk parçasıyla AYNI durakları izleyen diğer desenler (34 / 34AS / 34BZ…): [(desen, başlangıç sırası)]"""
    seg = [line_stops[lid][k][1] for k in range(i, j + 1)]
    out = []
    for c in desen_at[seg[0]] & desen_at[seg[-1]]:
        cs = [s for _, s, _ in line_stops[c]]
        for p in (k for k, s in enumerate(cs) if s == seg[0]):
            if cs[p:p + len(seg)] == seg:
                out.append((c, p)); break
    return out
''')

md(r'''
## 6. Dijkstra + Min-Heap
- **Maliyet bir tuple:** en hızlı `(dk,)`, az aktarma `(biniş sayısı, dk)`, az yürüme `(araç dk + 4 × yürüme dk,)`.
- **Durum = (düğüm, son kenar türü)** → iki kural: (1) yürüme üstüne yürüme yok, (2) binip hemen inmek yok.
- **Tembel silme:** heap'teki eski kayıt çıkınca atlanır. Maliyetler negatif değil → sonuç kesin. O((V + E) log V).
''')
py(r'''
import heapq, itertools

VARIS = ("__VARIŞ__", "end")

def dijkstra(adj, sources, targets, objective="time", walks=None, banned=frozenset()):
    """sources / targets: {durak: o durağa yürüme dk}. banned: kullanılmayacak desenler (alternatif için)."""
    walks = WALKS["normal"] if walks is None else walks

    def cost_of(minutes, kind):
        if objective == "transfers":
            return (1 if kind == "board" else 0, minutes)
        if objective == "walk" and kind in ("walk", "walk_end"):
            return (minutes * WALK_WEIGHT,)
        return (minutes,)

    def add(a, b):
        return tuple(x + y for x, y in zip(a, b))

    zero = (0, 0.0) if objective == "transfers" else (0.0,)
    best, prev, heap, sayac = {}, {}, [], itertools.count()
    for s, w in sources.items():
        state = (s, "walk" if w > 0 else "start")
        best[state] = add(zero, cost_of(w, "walk"))
        heapq.heappush(heap, (best[state], next(sayac), state))
    done = set()
    while heap:
        cost, _, state = heapq.heappop(heap)             # en ucuz durum
        if state in done:
            continue                                     # tembel silme
        done.add(state)
        if state == VARIS:
            return cost, rebuild_path(prev, state), len(done)
        node, last = state
        if node in targets and not (last == "walk" and targets[node] > 0):
            new = add(cost, cost_of(targets[node], "walk_end"))
            if VARIS not in best or new < best[VARIS]:
                best[VARIS] = new
                prev[VARIS] = (state, targets[node], "walk_end", None)
                heapq.heappush(heap, (new, next(sayac), VARIS))
        edges = adj.get(node, ())
        if isinstance(node, str) and last != "walk":     # kural 1
            edges = itertools.chain(edges, walks.get(node, ()))
        for nxt, minutes, kind, lid in edges:
            if kind == "alight" and last == "board":
                continue                                 # kural 2
            if kind == "board" and lid in banned:
                continue
            nstate = (nxt, kind)
            new = add(cost, cost_of(minutes, kind))
            if nstate not in best or new < best[nstate]:
                best[nstate] = new
                prev[nstate] = (state, minutes, kind, lid)
                heapq.heappush(heap, (new, next(sayac), nstate))
    return None, [], len(done)

def rebuild_path(prev, state):
    path = []
    while state in prev:
        p, minutes, kind, lid = prev[state]
        path.append((p[0], state[0], minutes, kind, lid))
        state = p
    return path[::-1]

def tek_kaynak(adj, sources, walks, limit, hedefler):
    """Hedefsiz Dijkstra: kaynaktan hedef duraklara en kısa süre {durak: dk}; hepsine ulaşınca durur."""
    best, heap, done, out, sayac = {}, [], set(), {}, itertools.count()
    kalan = set(hedefler)
    for s, w in sources.items():
        heapq.heappush(heap, (w, next(sayac), (s, "walk" if w > 0 else "start")))
    while heap and kalan:
        c, _, st = heapq.heappop(heap)
        if c > limit:
            break
        if st in done:
            continue
        done.add(st)
        node, last = st
        if isinstance(node, str) and last != "board" and node not in out:
            out[node] = c; kalan.discard(node)
        edges = adj.get(node, ())
        if isinstance(node, str) and last != "walk":
            edges = itertools.chain(edges, walks.get(node, ()))
        for nxt, m, kind, _ in edges:
            if not (kind == "alight" and last == "board") and c + m < best.get((nxt, kind), 1e18):
                best[(nxt, kind)] = c + m
                heapq.heappush(heap, (c + m, next(sayac), (nxt, kind)))
    return out
''')

md("## 7. Yer arama: durak, adres, mekân, konum")
py(r'''
lines_at, modes_at = defaultdict(set), defaultdict(set)
for lid, seq in line_stops.items():
    for _, sid, _ in seq:
        lines_at[sid].add(lines[lid]["short"]); modes_at[sid].add(lines[lid]["mode"])
ISTASYONLAR = [sid for sid in stops if sid.startswith("R")]
_ist_tree = cKDTree([(stops[s]["lon"] * KX, stops[s]["lat"] * KY) for s in ISTASYONLAR])

def yakin_istasyon(lat, lon):
    d, i = _ist_tree.query((lon * KX, lat * KY))
    return stops[ISTASYONLAR[i]]["name"], d / 1000

IKON = {"Marmaray": "🚆", "Metro": "🚇", "Tramvay": "🚊", "Füniküler": "🚞", "Teleferik": "🚡",
        "Vapur": "⛴️", "Metrobüs": "🚍", "Otobüs": "🚌"}

def durak_yerleri(query, limit=5):
    """Adında sorgu geçen duraklar; aynı adlı ama uzak duraklar ayrı seçenek (ör. 4 ayrı Taşköprü)."""
    names = index.search(query) or index.suggest(query)
    yerler = []
    for n in names:
        gruplar = []
        for sid in sorted(index.by_name[n], key=lambda i: -len(lines_at[i])):
            s = stops[sid]
            for g in gruplar:
                if haversine_m(stops[g[0]]["lat"], stops[g[0]]["lon"], s["lat"], s["lon"]) <= PLACE_RADIUS_M:
                    g.append(sid); break
            else:
                gruplar.append([sid])
        for g in gruplar:
            h = stops[g[0]]
            modlar = set().union(*(modes_at[i] for i in g))
            ikon = next((IKON[m] for m in IKON if m in modlar and m != "Otobüs"), "🚏")
            ist, km = yakin_istasyon(h["lat"], h["lon"])
            yer = "istasyon / iskele" if g[0].startswith("R") else f"{ist} yakını" if km <= 3 else f"{ist} ({km:.0f} km)"
            hatlar = sorted(set().union(*(lines_at[i] for i in g)))
            alt = f"{yer} · {', '.join(hatlar[:4])}{'…' if len(hatlar) > 4 else ''}"
            yerler.append({"label": f"{ikon} {tr_baslik(h['name'])} — {alt}", "name": tr_baslik(h["name"]), "lat": h["lat"], "lon": h["lon"],
                           "stops": {i: 0.0 for i in g}})
        if len(yerler) >= limit:
            break
    return yerler[:limit]

_geo_cache = {}
def adres_yerleri(query, limit=3):
    """Adres / mekân arama (Photon, OpenStreetMap). İnternet yoksa boş liste."""
    q = query.strip()
    if len(q) < 3:
        return []
    if q not in _geo_cache:
        try:
            r = requests.get("https://photon.komoot.io/api/", timeout=3,
                             params={"q": q, "limit": limit, "lat": 41.02, "lon": 28.98, "bbox": "27.9,40.7,29.95,41.65"},
                             headers={"User-Agent": "gitgez-ders-projesi/1.0"})
            r.raise_for_status()
            _geo_cache[q] = [(f["properties"], f["geometry"]["coordinates"]) for f in r.json().get("features", [])]
        except Exception:
            _geo_cache[q] = []
    out = []
    for p, (lon, lat) in _geo_cache[q]:
        ad = p.get("name") or p.get("street")
        if ad and istanbulda(lat, lon):
            alt = ", ".join(dict.fromkeys(x for x in (p.get("district"), p.get("city")) if x))
            out.append({"label": f"📍 {ad} — {alt}" if alt else f"📍 {ad}", "name": ad, "lat": lat, "lon": lon, "stops": None})
    return out

def yer_ara(query):
    """Önce adı birebir tutan durak, sonra adresler, sonra diğer duraklar (en fazla 6 seçenek)."""
    d, a = durak_yerleri(query), adres_yerleri(query)
    tam = [p for p in d if normalize(p["name"]) == normalize(query)]
    return (tam + a[:2] + [p for p in d if p not in tam] + a[2:])[:6]

def konum_yeri(lat, lon):
    """Tarayıcıdan gelen konum (📍) için yer sözlüğü."""
    return {"label": f"📍 Konumum — {lat:.4f}, {lon:.4f}", "name": "Konumum", "lat": lat, "lon": lon, "stops": None}

def erisim(P, yon="cikis", kural="normal"):
    """Yerden (çıkış) / yere (varış) yürüyerek ulaşılan duraklar {durak: dk}. Durak seçildiyse kendi durakları 0 dk."""
    key = ("_acc", yon, kural, KOSUL["K"])
    if key not in P:
        acc = dict(P["stops"] or {})
        if not P["stops"]:
            acc.update(nokta_erisim(P["lat"], P["lon"], yon, kural))
        P[key] = acc
    return P[key]
''')

md(r'''
## 8. Rota: en iyi + en fazla 2 alternatif, ara duraklar, gerçek kalkış saatleri
1. Seçilen önceliğe göre **Dijkstra** → en iyi rota.
2. Onun hatlarını (+ aynı durakları izleyen eşdeğer hatları) yasakla, tekrar ara → **alternatif 1**;
   iki rotanın hatlarını yasakla → **alternatif 2**. En iyisinden 30 dk'dan uzun alternatif gösterilmez.
3. **Ara durak** varsa her ardışık çift için en iyi rota; istenirse sıra **Held-Karp** ile en kısa yapılır.
4. **Zaman çizelgesi:** Dijkstra ortalama beklemeyle planlar; sonra rota gerçek kalkış saatleriyle (GTFS) yeniden
   zamanlanır: her binişte o duraktan geçen ilk araç. Raylı sistemde saatler tarifeden, otobüste ≈ (yolculuk tahmini).
''')
py(r'''
PSEUDO = {}                                              # başlangıç/varış/ara durak yerleri için geçici "durak"

def info(sid):
    return stops.get(sid) or PSEUDO[sid]

def tr_baslik(s):
    """'SÖĞÜTLÜÇEŞME METROBÜS' -> 'Söğütlüçeşme Metrobüs' (Türkçe İ/ı kuralıyla; 'ŞH.' gibi kısaltmalar kalır)"""
    if not s or not s.isupper():
        return s
    def kelime(w):
        if "." in w or len(w) <= 2:
            return w
        k = w.replace("I", "ı").replace("İ", "i").lower()
        return k[0].replace("i", "İ").replace("ı", "I").upper() + k[1:]
    return " ".join(kelime(w) for w in s.split())

def ad(sid):
    return tr_baslik(info(sid)["name"])

def to_legs(path, accA, oid, did):
    """Dijkstra yolunu parçalara çevirir. oid/did: başlangıç ve varış yerinin geçici "durak" kimliği."""
    legs = []
    first = path[0][0]
    if accA.get(first, 0) > 0:
        legs.append({"type": "walk", "from": oid, "to": first, "min": accA[first]})
    for u, v, minutes, kind, lid in path:
        if kind == "board":
            legs.append({"type": "ride", "line": lid, "i": v[1], "j": v[1], "from": u, "to": u,
                         "wait": minutes - BOARD_PENALTY, "ride": 0.0, "stops": [u]})
        elif kind == "ride":
            sid = line_stops[lid][v[1]][1]
            L = legs[-1]
            L["ride"] += minutes; L["to"] = sid; L["stops"].append(sid); L["j"] = v[1]
        elif kind in ("walk", "walk_end") and minutes > 0:
            legs.append({"type": "walk", "from": u, "to": did if kind == "walk_end" else v, "min": minutes})
    return legs

def zenginlestir(legs, gun, saat, kural):
    """Yürümelere sokak yolu; araç parçalarına aynı güzergâhtaki diğer hatlar (birleşik, daha kısa bekleme)."""
    for L in legs:
        if L["type"] == "walk":
            a, b = info(L["from"]), info(L["to"])
            L["yol"] = yol_bul(a["lat"], a["lon"], b["lat"], b["lon"], kural)
            L["min"] = L["yol"]["tmin"]
        else:
            es = [(c, p) for c, p in esdeger_desenler(L["line"], L["i"], L["j"]) if wait_at(c, gun, saat) is not None]
            L["esdeger"] = sorted(set(es) | {(L["line"], L["i"])}, key=lambda x: x[0] != L["line"])
            L["hatlar"] = list(dict.fromkeys("Marmaray" if lines[m]["mode"] == "Marmaray" else lines[m]["short"]
                                             for c, _ in L["esdeger"] for m in UYELER[c]))
            n = sum(hours.get((m, gun), [0] * 24)[saat] for c, _ in L["esdeger"] for m in UYELER[c])
            if n > 0:
                L["wait"] = min(L["wait"], min(max(60 / n / 2, 1.0), MAX_WAIT))
    return legs

_kum_cache = {}
def ilk_duraktan(c, p, gun, saat):
    """Desenin ilk durağından p. durağına yolculuk süresi (dk)."""
    k = (c, p, gun, saat, KOSUL["trafik"])
    if k not in _kum_cache:
        _kum_cache[k] = sum(ride_dk(c, i, gun, saat) for i in range(p))
    return _kum_cache[k]

def gecisler(L, gun, saat, t, n=3):
    """Ride parçasının biniş durağından t dakikasından sonra geçecek ilk n araç (gerçek kalkış + yolculuk)."""
    zaman = []
    for c, p in L["esdeger"]:
        off = ilk_duraktan(c, p, gun, saat)
        for m in UYELER[c]:
            zaman += [x + off for x in KALKIS.get((m, gun), ())]
    zaman = sorted({round(x) % 1440 for x in zaman})
    sonra = [x for x in zaman if x >= t - 0.01] + [x + 1440 for x in zaman]    # gece yarısını geçerse ertesi gün
    return sonra[:n]

def zamanla(r, gun, saat, t0):
    """Rotayı gerçek kalkış saatleriyle zamanlar: her parçaya başlangıç/bitiş dakikası yazar, toplamı günceller."""
    t = t0
    for L in r["legs"]:
        L["bas"] = t
        if L["type"] == "walk":
            t += L["min"]
        else:
            g = gecisler(L, gun, saat, t)
            tarifeli = any(KALKIS.get((m, gun)) for c, _ in L["esdeger"] for m in UYELER[c])
            if tarifeli and not (g and g[0] - t <= 90):
                r["gecersiz"] = True                     # tarifesi var ama 90 dk içinde sefer yok (ör. gece vapuru)
            if g and g[0] - t <= 90:
                L["kalkis"], L["sonraki"], L["tarife"] = g[0], g[1:], True
                L["bekle"] = g[0] - t
            else:                                        # kalkış verisi yok: ortalama bekleme
                L["kalkis"], L["sonraki"], L["tarife"], L["bekle"] = t + L["wait"], [], False, L["wait"]
            t = L["kalkis"] + L["ride"]
        L["bit"] = t
    r["t0"], r["t1"] = t0, t
    r["oz"]["total"] = t - t0
    return r

def ozetle(legs):
    walk = sum(L["min"] for L in legs if L["type"] == "walk")
    rides = [L for L in legs if L["type"] == "ride"]
    return {"total": walk + sum(L["wait"] + L["ride"] for L in rides), "walk": walk,
            "transfers": max(len(rides) - 1, 0), "climb": sum(L["yol"]["climb"] for L in legs if L["type"] == "walk"),
            "walk_m": sum(L["yol"]["len"] for L in legs if L["type"] == "walk")}

KRITER = {"süre": "time", "aktarma": "transfers", "yürüme": "walk"}
SIRALA = {"süre": lambda r: (round(r["oz"]["total"]),),
          "aktarma": lambda r: (r["oz"]["transfers"], round(r["oz"]["total"])),
          "yürüme": lambda r: (round(r["oz"]["walk"]), round(r["oz"]["total"]))}

def _hatlari(legs):
    """Bir rotanın kullandığı desenler + eşdeğerleri (yasaklamak için)."""
    return {c for L in legs if L["type"] == "ride" for c, _ in esdeger_desenler(L["line"], L["i"], L["j"])} | \
           {L["line"] for L in legs if L["type"] == "ride"}

def adaylar_bul(A, B, gun, saat, kriter, kural, alternatif=True):
    """İki yer arası aday rotalar (parça listeleri): en iyi + (alternatif=True ise) en fazla 2 alternatif + yürüyüş."""
    adj, _ = get_graph(gun, saat)
    accA, accB = erisim(A, "cikis", kural), erisim(B, "varis", kural)
    oid, did = "@" + A["label"], "@" + B["label"]         # her yerin kendi geçici kimliği (ara duraklarda karışmasın)
    PSEUDO[oid], PSEUDO[did] = A, B
    out, yasak = [], set()
    for k in range(1 + (ALT_MAKS if alternatif else 0)):
        _, yol, _ = dijkstra(adj, accA, accB, KRITER[kriter], WALKS[kural], frozenset(yasak))
        if not yol:
            break
        legs = to_legs(yol, accA, oid, did)
        out.append(legs)
        yeni = _hatlari(legs)
        if not yeni:                                     # hiç araç kullanmıyor: alternatif aranmaz
            break
        yasak |= yeni                                    # bir sonraki arama bu hatları kullanamaz
    if haversine_m(A["lat"], A["lon"], B["lat"], B["lon"]) <= 2400:
        y = yol_bul(A["lat"], A["lon"], B["lat"], B["lon"], kural)
        if not y["yedek"]:
            out.append([{"type": "walk", "from": oid, "to": did, "min": y["tmin"]}])
    return out

def imza(legs):
    return tuple(L["line"] for L in legs if L["type"] == "ride") or ("yürüme",)

def tek_bacak(P, Q, gun, saat, t0, kriter, kural):
    """Ara duraklı rotada iki yer arası en iyi rota, zamanlanmış (en iyisinin seferi yoksa alternatifler denenir)."""
    rotalar = []
    for legs in adaylar_bul(P, Q, gun, saat, kriter, kural):
        zenginlestir(legs, gun, saat, kural)
        r = zamanla({"legs": legs, "oz": ozetle(legs)}, gun, saat, t0)
        if not r.get("gecersiz"):
            rotalar.append(r)
    return min(rotalar, key=SIRALA[kriter]) if rotalar else None
''')

py(r'''
INF = float("inf")

def sure_matrisi(yerler, gun, saat, kural="normal"):
    """M[i][j]: i'den j'ye en kısa süre (dk). Her yer için TEK kaynaklı Dijkstra (n Dijkstra, n² değil)
    + yakın çiftlerde sokaktan yürüme."""
    n = len(yerler)
    # 1) Yürüme: hepsini kapsayan TEK sokak alt grafında, bütün yerlerden birden scipy Dijkstra
    xs, ys = [P["lon"] * KX for P in yerler], [P["lat"] * KY for P in yerler]
    G, _, loc = _altgraf(min(xs) - 900, max(xs) + 900, min(ys) - 900, max(ys) + 900, kural)
    dug = [next(((loc[k], d / WALK_M_PER_MIN) for k, d in yakin_dugumler(P["lat"], P["lon"], k=6, r=400) if loc[k] >= 0),
                (0, INF)) for P in yerler]
    yuru = sp_dijkstra(G, directed=True, indices=[d[0] for d in dug], limit=60)
    # 2) Toplu taşıma: her yerden TEK kaynaklı Dijkstra, diğer yerlerin duraklarına ulaşınca durur
    adj, _ = get_graph(gun, saat)
    varis = [erisim(P, "varis", kural) for P in yerler]
    M = [[0.0] * n for _ in range(n)]
    for i, P in enumerate(yerler):
        d = tek_kaynak(adj, erisim(P, "cikis", kural), WALKS[kural], 240,
                       {s for j in range(n) if j != i for s in varis[j]})
        for j in range(n):
            if i != j:
                t = min((d[s] + w for s, w in varis[j].items() if s in d), default=INF)
                w_ = (float(yuru[i, dug[j][0]]) + dug[i][1] + dug[j][1]) * KOSUL["K"]
                M[i][j] = min(t, w_)
    return M

def held_karp(M):
    """Ara durakların en kısa sırası (başlangıç 0 ve bitiş n-1 sabit). Dinamik programlama (kargo / gezgin satıcı):
    dp[(küme, v)] = küme'deki durakların hepsini gezip v'de bitmenin en kısa süresi.
    dp[(küme, v)] = min over u in küme−{v} of dp[(küme−{v}, u)] + M[u][v].   Zaman O(n²·2ⁿ), bellek O(n·2ⁿ)."""
    n = len(M); son = n - 1
    ara = list(range(1, son))
    if not ara:
        return M[0][son], [0, son]
    bit = {v: 1 << b for b, v in enumerate(ara)}
    dp = {(bit[v], v): (M[0][v], 0) for v in ara}           # tek duraklık kümeler
    for boy in range(2, len(ara) + 1):
        for alt in itertools.combinations(ara, boy):
            kume = sum(bit[v] for v in alt)
            for v in alt:
                onceki = kume ^ bit[v]
                dp[(kume, v)] = min((dp[(onceki, u)][0] + M[u][v], u) for u in alt if u != v)
    tam = (1 << len(ara)) - 1
    toplam, v = min((dp[(tam, u)][0] + M[u][son], u) for u in ara)
    sira, kume = [], tam
    while v != 0:                                        # geri izleme: her adımda "önceki" durağa git
        sira.append(v)
        v, kume = dp[(kume, v)][1], kume ^ bit[v]
    return toplam, [0] + sira[::-1] + [son]

_rota_cache = {}
def rota_bul(A, B, ara=(), kalma=(), gun="hi", saat=8, dakika=0, kriter="süre", kural="normal", hava="oto",
             sirala=False):
    """Dönüş: {"rotalar": [...], "mesaj": str|None, "sira": [...]|None}
    ara: ara duraklar (yer sözlükleri), kalma: her ara durakta kalınacak dk."""
    kosul_ayarla(gun, saat, hava)
    yerler = [A, *ara, B]
    disarida = [P["name"] for P in yerler if not istanbulda(P["lat"], P["lon"])]
    if disarida:
        return {"rotalar": [], "mesaj": f"İstanbul dışında: {', '.join(disarida)}. Toplu taşıma verisi yalnızca İstanbul için."}
    ayni = [f"{P['name']} → {Q['name']}" for P, Q in zip(yerler, yerler[1:])
            if haversine_m(P["lat"], P["lon"], Q["lat"], Q["lon"]) < AYNI_YER_M]
    if ayni:
        return {"rotalar": [], "mesaj": f"Aynı yer (50 m içinde): {', '.join(ayni)}. Farklı bir yer seçin."}
    t0 = saat * 60 + dakika
    key = (tuple(P["label"] for P in yerler), tuple(kalma), gun, t0, kriter, kural, KOSUL["etiket"], KOSUL["trafik"], sirala)
    if key in _rota_cache:
        return _rota_cache[key]
    sonuc = {"rotalar": [], "mesaj": None, "sira": None}
    if not ara:                                          # tek bacak: en iyi + alternatifler
        gorulen = set()
        for legs in adaylar_bul(A, B, gun, saat, kriter, kural):
            if imza(legs) in gorulen:
                continue
            gorulen.add(imza(legs))
            zenginlestir(legs, gun, saat, kural)
            r = zamanla({"legs": legs, "oz": ozetle(legs)}, gun, saat, t0)
            if not r.get("gecersiz"):
                sonuc["rotalar"].append(r)
        R = sorted(sonuc["rotalar"], key=SIRALA[kriter])
        R = [r for r in R[:1 + ALT_MAKS] if r["oz"]["total"] <= R[0]["oz"]["total"] + ALT_PAY] if R else []
        for k, r in enumerate(R):
            r["ad"] = "Önerilen" if k == 0 else f"Alternatif {k}"
        sonuc["rotalar"] = R
    else:                                                # ara duraklı: sırayla bacaklar
        kalma = list(kalma) + [0] * (len(ara) - len(kalma))
        if sirala and len(ara) >= 2:
            M = sure_matrisi(yerler, gun, saat, kural)
            _, sira = held_karp(M)
            verilen = sum(M[i][i + 1] for i in range(len(yerler) - 1))
            kazanc = verilen - sum(M[a][b] for a, b in zip(sira, sira[1:]))
            sonuc["sira"] = {"kazanc": max(kazanc, 0.0)}
            kalma = [kalma[i - 1] for i in sira[1:-1]]
            yerler = [yerler[i] for i in sira]
        t, bacaklar = t0, []
        for k, (P, Q) in enumerate(zip(yerler, yerler[1:])):
            h = min(int(t // 60), 23)
            r = tek_bacak(P, Q, gun, h, t, kriter, kural)
            if r is None:
                return {"rotalar": [], "mesaj": f"{P['name']} → {Q['name']}: bu saatte yol bulunamadı."}
            r["P"], r["Q"] = P, Q
            bacaklar.append(r)
            t = r["t1"]
            if k < len(kalma) and kalma[k]:
                r["kalma"] = kalma[k]; t += kalma[k]
        birlesik = {"ad": f"{len(yerler) - 2} ara duraklı rota", "bacaklar": bacaklar, "legs": [L for b in bacaklar for L in b["legs"]],
                    "t0": t0, "t1": t}
        birlesik["oz"] = dict(ozetle(birlesik["legs"]), total=t - t0,
                              transfers=sum(b["oz"]["transfers"] for b in bacaklar))
        sonuc["rotalar"], sonuc["yerler"] = [birlesik], yerler
    if not sonuc["rotalar"]:
        sonuc["mesaj"] = "Bu saatte rota bulunamadı. Başka bir saat ya da yürüyüş kuralı deneyin."
    _rota_cache[key] = sonuc
    return sonuc

def rota(nereden, nereye, gun="hi", saat=8, kriter="süre", hava="oto", ara=()):
    """Kodla kullanım: rota("Kadıköy", "Taksim", "hi", 8) ya da ara=["Karaköy"]"""
    A, B = yer_ara(nereden)[0], yer_ara(nereye)[0]
    s = rota_bul(A, B, [yer_ara(x)[0] for x in ara], (), gun, saat, 0, kriter, "normal", hava)
    if s["mesaj"]:
        print(s["mesaj"])
    for r in s["rotalar"]:
        parca = " › ".join(f"🚶{L['min']:.0f}" if L["type"] == "walk" else
                           f"{IKON.get(lines[L['line']]['mode'], '🚌')} {L['hatlar'][0]} ({saat_yaz(L['kalkis'])})"
                           for L in r["legs"])
        print(f"{r['ad']}: {saat_yaz(r['t0'])}–{saat_yaz(r['t1'])} {r['oz']['total']:.0f} dk · {parca}")

def saat_yaz(m):
    m = int(round(m))
    return f"{m // 60 % 24:02d}:{m % 60:02d}"

rota("Kadıköy", "Taksim")
''')

md("## 9. Sonuç ekranı: harita + rota kartları")
py(r'''
import json, html as _html, base64

LINE_COLOR = {"M1A": "#E2231A", "M1B": "#E2231A", "M2": "#009A4D", "M3": "#0098D8", "M4": "#E5007E", "M5": "#6F2A91",
              "M6": "#C49A6C", "M7": "#F49AC1", "M8": "#4A90D9", "M9": "#F5C400", "M10": "#8DC63F", "M11": "#8B6DB0",
              "M12": "#00A3A1", "T1": "#0067AC", "T3": "#8B5A2B", "T4": "#F39200", "T5": "#7B4A9E", "F1": "#8B5A2B"}
MODE_COLOR = {"Marmaray": "#00B5AD", "Metrobüs": "#D0101B", "Vapur": "#0B4F8A", "Otobüs": "#1A73E8"}
ROTA_RENK = ["#FF6647", "#22B8BF", "#7B61FF"]            # 1., 2., 3. rota (logo renkleri)
GUN_ADI = {"hi": "Hafta içi", "cmt": "Cumartesi", "paz": "Pazar"}

def _e(s):
    return _html.escape(str(s))

def hat_rengi(lid):
    L = lines[lid]
    return MODE_COLOR.get(L["mode"]) or LINE_COLOR.get(L["short"], "#5F6368")

def dk(x):
    return "<1" if 0 < x < 0.5 else f"{x:.0f}"

def harita(cizgiler, noktalar, etiketler=(), h=420):
    """Leaflet haritası (iframe). cizgiler: [{c, renk, kalin, kesikli, soluk, ipucu}], noktalar: [{lat, lon, ad, ikon}],
    etiketler: [{lat, lon, metin, renk}] (rota numaraları)."""
    doc = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.css">
<script src="https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js"></script>
<style>html,body,#m{{margin:0;height:100%}}.no{{width:26px;height:26px;border-radius:50%;color:#fff;font:700 13px Arial;
display:flex;align-items:center;justify-content:center;border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.4)}}</style>
</head><body><div id="m"></div><script>
const C = {json.dumps(cizgiler)}, N = {json.dumps(noktalar, ensure_ascii=False)}, E = {json.dumps(list(etiketler), ensure_ascii=False)};
const koyu = matchMedia('(prefers-color-scheme: dark)').matches;
const map = L.map('m');
L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_' + (koyu ? 'Dark' : 'Light') +
  '_Gray_Base/MapServer/tile/{{z}}/{{y}}/{{x}}', {{attribution: 'Tiles © Esri', maxZoom: 19, maxNativeZoom: 16}}).addTo(map);
const tum = [];
C.forEach(c => {{ tum.push(...c.c);
  if (!c.kesikli && !c.soluk) L.polyline(c.c, {{color: '#fff', weight: c.kalin + 4}}).addTo(map);
  const p = L.polyline(c.c, {{color: c.renk, weight: c.kalin, opacity: c.soluk ? .55 : 1,
    dashArray: c.kesikli ? '1 8' : null, lineCap: 'round'}}).addTo(map);
  if (c.ipucu) p.bindTooltip(c.ipucu); }});
N.forEach(n => {{ tum.push([n.lat, n.lon]);
  L.marker([n.lat, n.lon], {{icon: L.divIcon({{className: '', iconSize: [28, 28], iconAnchor: [14, 14],
    html: '<div style="font-size:22px;text-align:center">' + n.ikon + '</div>'}})}}).bindTooltip(n.ad).addTo(map); }});
E.forEach(e => L.marker([e.lat, e.lon], {{icon: L.divIcon({{className: '', iconSize: [26, 26], iconAnchor: [13, 13],
    html: '<div class="no" style="background:' + e.renk + '">' + e.metin + '</div>'}})}}).addTo(map));
if (tum.length) map.fitBounds(L.latLngBounds(tum), {{padding: [30, 30], maxZoom: 16}}); else map.setView([41.01, 28.98], 11);
</script></body></html>"""
    return f'<iframe class="harita" srcdoc="{_html.escape(doc)}" style="height:{h}px"></iframe>'

def cip(lid, hatlar=None):
    L = lines[lid]
    ad_ = "Marmaray" if L["mode"] == "Marmaray" else L["short"]
    ek = f" +{len(hatlar) - 1}" if hatlar and len(hatlar) > 1 else ""
    return f'<span class="hat" style="background:{hat_rengi(lid)}">{IKON.get(L["mode"], "🚌")} {_e(ad_)}{ek}</span>'

def yol_ustu_tuvaletler(legs, max_m=300):
    """Biniş/iniş noktalarına 300 m'den yakın aktif tuvaletler."""
    bulunan = {}
    for L in legs:
        if L["type"] == "ride":
            for sid in (L["from"], L["to"]):
                s = info(sid)
                for d, t in yakin_tuvaletler(s["lat"], s["lon"], n=2):
                    if d <= max_m and (t["id"] not in bulunan or d < bulunan[t["id"]][0]):
                        bulunan[t["id"]] = (d, t, s["name"])
    return sorted(bulunan.values(), key=lambda x: x[0])

def rota_cizgileri(r, renk, ana):
    out = []
    for L in r["legs"]:
        if L["type"] == "walk":
            out.append({"c": L["yol"]["coords"], "renk": "#5f6368" if ana else "#9aa0a6", "kesikli": True, "kalin": 5})
        else:
            out.append({"c": [[info(s)["lat"], info(s)["lon"]] for s in L["stops"]], "renk": hat_rengi(L["line"]) if ana else renk,
                        "kalin": 7 if ana else 5, "soluk": not ana, "ipucu": " / ".join(L["hatlar"][:3])})
    return out

def adimlar_html(legs, gun):
    out = []
    for L in legs:
        if L["type"] == "walk":
            y = L["yol"]
            yokus = f" · ↗ {y['climb']:.0f} m" if y["climb"] >= 5 else ""
            out.append(f'<li class="yuru"><b>{saat_yaz(L["bas"])}</b> 🚶 Yürü → {_e(ad(L["to"]))} '
                       f'<span class="mu">· {dk(L["min"])} dk · {y["len"]:.0f} m{yokus}</span></li>')
        else:
            n = len(L["stops"]) - 1
            yon = tr_baslik(stops[line_stops[L["line"]][-1][1]]["name"])
            isaret = "" if L["tarife"] and lines[L["line"]]["mode"] != "Otobüs" else "≈"
            sonraki = (f' · sonraki {", ".join(isaret + saat_yaz(x) for x in L["sonraki"])}' if L["sonraki"] else "")
            bekle = f' · {L["bekle"]:.0f} dk bekle' if L["bekle"] >= 1 else ""
            diger = f'<div class="mu">Aynı yoldan: {_e(", ".join(L["hatlar"][1:6]))}</div>' if len(L["hatlar"]) > 1 else ""
            out.append(f'<li><b>{isaret}{saat_yaz(L["kalkis"])}</b> {_e(ad(L["from"]))} {cip(L["line"])} '
                       f'<span class="mu">{_e(yon)} yönü{bekle}{sonraki}</span>{diger}'
                       f'<div><b>{isaret}{saat_yaz(L["bit"])}</b> {_e(ad(L["to"]))} <span class="mu">· in · '
                       f'{n} durak, {dk(L["ride"])} dk</span></div></li>')
    return "".join(out)

def rota_karti(r, k, gun):
    oz = r["oz"]
    ozet = " › ".join(f'<span class="w">🚶 {dk(L["min"])}</span>' if L["type"] == "walk" else cip(L["line"], L["hatlar"])
                      for L in r["legs"])
    arac = any(L["type"] == "ride" for L in r["legs"])
    bilgi = [f"🚶 {oz['walk']:.0f} dk", f"{oz['transfers']} aktarma" if arac else "sadece yürüyüş"]
    if oz["climb"] >= 10:
        bilgi.append(f"↗ {oz['climb']:.0f} m")
    wc = yol_ustu_tuvaletler(r["legs"]) if arac else []
    if wc:
        bilgi.append(f'🚻 {len(wc)}')
    if "bacaklar" in r:                                  # ara duraklı rota: bacak bacak
        govde = ""
        for b in r["bacaklar"]:
            govde += f'<div class="bolum">📍 {_e(tr_baslik(b["P"]["name"]))} → {_e(tr_baslik(b["Q"]["name"]))}</div><ol class="adim">{adimlar_html(b["legs"], gun)}</ol>'
            if b.get("kalma"):
                govde += f'<div class="kal">⏸ {_e(tr_baslik(b["Q"]["name"]))}: {b["kalma"]} dk ({saat_yaz(b["t1"])}–{saat_yaz(b["t1"] + b["kalma"])})</div>'
        govde += f'<div class="bolum">🏁 {saat_yaz(r["t1"])} varış</div>'
    else:
        govde = f'<ol class="adim">{adimlar_html(r["legs"], gun)}<li class="son"><b>{saat_yaz(r["t1"])}</b> 🏁 Varış</li></ol>'
    tuv = ("<details><summary>🚻 Yol üstündeki tuvaletler</summary><ul>" +
           "".join(f'<li>{_e(t["ad"].title())} <span class="mu">— {_e(yer)} durağına {d:.0f} m</span></li>' for d, t, yer in wc[:5])
           + "</ul></details>") if wc else ""
    return (f'<div class="kart"><div class="ust"><span class="no" style="background:{ROTA_RENK[k % 3]}">{k + 1}</span>'
            f'<span class="rad">{_e(r["ad"])}</span><span class="saat">{saat_yaz(r["t0"])} → {saat_yaz(r["t1"])}</span>'
            f'<span class="sure">{oz["total"]:.0f}<small> dk</small></span></div>'
            f'<div class="ozet">{ozet}</div><div class="mu">{" · ".join(bilgi)}</div>{govde}{tuv}</div>')

def rota_sonucu(A, B, s, gun, t0):
    """Arayüz için: (harita HTML, kartlar HTML)"""
    yerler = s.get("yerler") or [A, B]
    noktalar = [{"lat": P["lat"], "lon": P["lon"], "ad": tr_baslik(P["name"]), "ikon": "🟢" if i == 0 else "🔴" if i == len(yerler) - 1 else "📍"}
                for i, P in enumerate(yerler)]
    bilgi = f'<div class="bilgi"><b>{GUN_ADI[gun]} {saat_yaz(t0)}</b> · {_e(KOSUL["etiket"])}' + \
            (" · 🚦 trafik" if KOSUL["trafik"] else "") + "</div>"
    if KOSUL["uyari"]:
        bilgi += f'<div class="uyari">⚠ {_e(KOSUL["uyari"])}</div>'
    if s.get("sira"):
        bilgi += f'<div class="bilgi">🔀 Sıra en kısa olacak şekilde düzenlendi (Held-Karp): ' + \
                 (f'{s["sira"]["kazanc"]:.0f} dk kazanç' if s["sira"]["kazanc"] >= 1 else "verilen sıra zaten en kısası") + "</div>"
    if not s["rotalar"]:
        return harita([], noktalar), bilgi + f'<div class="bos">{_e(s["mesaj"])}</div>'
    cizgi, etiket = [], []
    for k in reversed(range(len(s["rotalar"]))):         # önerilen en üstte çizilsin
        r = s["rotalar"][k]
        cizgi += rota_cizgileri(r, ROTA_RENK[k % 3], k == 0)
        if len(s["rotalar"]) > 1:
            rl = [p for L in r["legs"] if L["type"] == "ride" for p in [[info(x)["lat"], info(x)["lon"]] for x in L["stops"]]]
            if rl:
                m = rl[len(rl) // 2]
                etiket.append({"lat": m[0], "lon": m[1], "metin": k + 1, "renk": ROTA_RENK[k % 3]})
    return harita(cizgi, noktalar, etiket), bilgi + "".join(rota_karti(r, k, gun) for k, r in enumerate(s["rotalar"]))
''')

md("## 10. Keşfet: 🚻 tuvalet · ⛰️ yokuş · 🧳 gezi (beta)")
py(r'''
with open(f"{DATA_DIR}/tuvaletler.csv", encoding="utf-8") as f:
    TUVALETLER = [dict(r, lat=float(r["lat"]), lon=float(r["lon"])) for r in csv.DictReader(f)]

def yakin_tuvaletler(lat, lon, n=5, aktif=True, bakim=False, istasyon=False):
    """En yakın n tuvalet: heapq.nsmallest (Min-Heap) ile, O(N log n)."""
    aday = ((haversine_m(lat, lon, t["lat"], t["lon"]), t) for t in TUVALETLER
            if (not aktif or t["durum"] == "Aktif") and (not bakim or t["bakim_odasi"] == "Var")
            and (not istasyon or t["hizmet_yeri"] == "Ulaşım"))
    return heapq.nsmallest(n, aday, key=lambda x: x[0])

def tuvalet_sonucu(P, filtre):
    kosul_ayarla("hi", 12, "acik", trafik=False)
    bulunan = yakin_tuvaletler(P["lat"], P["lon"], 5, "Sadece aktif" in filtre, "Bebek bakım odası" in filtre,
                               "İstasyonda" in filtre)
    noktalar, cizgi, satir = [{"lat": P["lat"], "lon": P["lon"], "ad": P["name"], "ikon": "🟢"}], [], []
    for k, (d, t) in enumerate(bulunan):
        noktalar.append({"lat": t["lat"], "lon": t["lon"], "ad": t["ad"].title(), "ikon": "🚻"})
        if d <= 2500:
            y = yol_bul(P["lat"], P["lon"], t["lat"], t["lon"])
            yol = f"🚶 {y['tmin']:.0f} dk · {y['len']:.0f} m"
            if k == 0:
                cizgi.append({"c": y["coords"], "renk": "#FF6647", "kesikli": True, "kalin": 5})
        else:
            yol = f"{d / 1000:.1f} km — Rota sekmesinden gidebilirsiniz"
        cipler = "".join(f'<span class="cip">{x}</span>' for x in
                         [t["ilce"].title(), "bakım odası" if t["bakim_odasi"] == "Var" else None,
                          "istasyonda" if t["hizmet_yeri"] == "Ulaşım" else None] if x)
        satir.append(f'<li><b>{_e(t["ad"].title())}</b> {cipler}<div class="mu">{yol}</div></li>')
    govde = f'<ol class="adim">{"".join(satir)}</ol>' if bulunan else '<div class="bos">Bu filtrelerle tuvalet yok.</div>'
    return harita(cizgi, noktalar), f'<div class="bilgi"><b>🚻 {_e(P["name"])} yakınındaki tuvaletler</b></div>{govde}'

def egim_rengi(g):
    g = abs(g)
    return "#34a853" if g < 5 else "#a3c644" if g < 8 else "#fbbc04" if g < 10 else "#f57c00" if g < 15 else "#d93025"

def yokus_sonucu(P, yaricap=800):
    """Çevredeki sokakların eğimi: %5'ten dik sokaklar renkli; en dik sokaklar listesi."""
    r = yaricap
    la0, la1, lo0, lo1 = P["lat"] - r / KY, P["lat"] + r / KY, P["lon"] - r / KX, P["lon"] + r / KX
    a0, a1 = G_PTR[:-1], G_PTR[1:] - 1
    m = (np.maximum(G_LAT[a0], G_LAT[a1]) >= la0) & (np.minimum(G_LAT[a0], G_LAT[a1]) <= la1) & \
        (np.maximum(G_LON[a0], G_LON[a1]) >= lo0) & (np.minimum(G_LON[a0], G_LON[a1]) <= lo1) & (G_GMAX >= 5)
    ids = np.nonzero(m)[0]
    ids = ids[np.argsort(-G_GMAX[ids])[:5000]]
    cizgi, en_dik = [], {}
    for g in ids.tolist():
        a, b = int(G_PTR[g]), int(G_PTR[g + 1])
        c = np.round(np.c_[G_LAT[a:b], G_LON[a:b]].astype(float), 6).tolist()
        ad = str(SOKAK_ADI[G_NAME[g]])
        cizgi.append({"c": c, "renk": egim_rengi(G_GMAX[g]), "kalin": 4 if G_GMAX[g] >= 10 else 3,
                      "ipucu": f"{ad or 'isimsiz sokak'} · en dik %{int(G_GMAX[g])}"})
        if ad and G_LEN[g] >= 30 and int(G_GMAX[g]) > en_dik.get(ad, 0):
            en_dik[ad] = int(G_GMAX[g])
    liste = "".join(f'<li><b>{_e(ad)}</b> <span class="cip" style="background:{egim_rengi(x)};color:#fff">%{x}</span></li>'
                    for ad, x in sorted(en_dik.items(), key=lambda kv: -kv[1])[:8])
    lejant = "".join(f'<span class="cip" style="background:{c};color:#fff">{t}</span>' for c, t in
                     [("#a3c644", "%5–8"), ("#fbbc04", "%8–10"), ("#f57c00", "dik %10–15"), ("#d93025", "çok dik %15+")])
    return (harita(cizgi, [{"lat": P["lat"], "lon": P["lon"], "ad": P["name"], "ikon": "🟢"}]),
            f'<div class="bilgi"><b>⛰️ {_e(P["name"])} çevresi ({yaricap} m)</b></div><div>{lejant}</div>'
            f'<div class="mu" style="margin-top:8px">En dik sokaklar</div><ol class="adim">{liste}</ol>')
''')

md(r'''
### 🧳 Gezi planı (beta)
0-1 knapsack + sıra: çanta = süre, eşya = yer, değer = puan. **Backtracking + dal budama**: kalan süreyi en iyi puan/süre
oranlı yerlerle kesirli dolduran iyimser **üst sınır** (kesirli knapsack) en iyi planı geçemiyorsa dal açılmaz.
Kurallar: açılış/kapanış, kapalı günler, son giriş, Cuma namazı arası.
''')
py(r'''
BOLGELER = ["Fatih", "Balat", "Beyoğlu", "Beşiktaş", "Kadıköy", "Üsküdar"]
GUN_ADLARI = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
GIRIS_PAYI, GEZI_MAKS_ADAY, CUMA_ARASI = 10, 12, (12 * 60, 14 * 60 + 30)

def _dk(s):
    h, m = map(int, s.split(":")); return h * 60 + m

with open(f"{DATA_DIR}/gezi_yerleri.csv", encoding="utf-8") as f:
    YERLER = []
    for r in csv.DictReader(f):
        y = {"ad": r["ad"], "bolge": r["bolge"], "tur": r["tur"], "lat": float(r["lat"]), "lon": float(r["lon"]),
             "sure": int(r["sure_dk"]) + int(r["kuyruk_dk"]) + (GIRIS_PAYI if r["tur"] == "yer" else 0),
             "saat": {m: tuple(map(_dk, r[m].split("-"))) for m in ("yaz", "kis")}, "gise": int(r["gise_dk"]),
             "kapali": {int(g) for g in r["kapali_gun"].split(",") if g}, "cuma": r["cuma_ogle"] == "1"}
        p = {k: int(r[k]) for k in ("populerlik", "tarih", "manzara", "eglence", "kultur")}
        y["puan"] = 3 * p["populerlik"] ** 2 + 2 * (p["tarih"] + p["manzara"] + p["eglence"] + p["kultur"])
        if y["tur"] == "gecis":
            y["puan"] = round(y["puan"] * 0.6)           # yol üstünde bakılıp geçilen yerler daha az puan
        YERLER.append(y)

def acik_yerler(bolge, tarih):
    mev = "kis" if tarih.month in (11, 12, 1, 2, 3) else "yaz"
    out = []
    for y in YERLER:
        if y["bolge"] == bolge and tarih.weekday() not in y["kapali"]:
            a, k = y["saat"][mev]
            out.append(dict(y, acilis=a, kapanis=k, son_giris=k - y["gise"],
                            ara=CUMA_ARASI if y["cuma"] and tarih.weekday() == 4 else None))
    return out

def ziyaret(y, varis):
    """(giriş, çıkış) ya da None. Erken varılırsa açılış, Cuma namazında bitişi beklenir."""
    giris = max(varis, y["acilis"])
    if y["ara"] and giris < y["ara"][1] and giris + y["sure"] > y["ara"][0]:
        giris = y["ara"][1]
    if giris > y["son_giris"] or giris + y["sure"] > y["kapanis"]:
        return None
    return giris, giris + y["sure"]

def _nokta(y):
    return {"label": y["ad"], "name": y["ad"], "lat": y["lat"], "lon": y["lon"], "stops": None}

def gezi_backtracking(aday, T, bas, t0, bitis):
    """En iyi sıra ve sayaçlar. Değer = Σ puan − (yol + bekleme dk)."""
    n = len(aday)
    en_az_gelis = [min([bas[j]] + [T[i][j] for i in range(n) if i != j]) for j in range(n)]
    maliyet = [en_az_gelis[j] + aday[j]["sure"] for j in range(n)]
    oran_sirasi = sorted(range(n), key=lambda j: -aday[j]["puan"] / maliyet[j])
    en_iyi, sayac = {"deger": 0.0, "sira": []}, {"dugum": 0, "budama": 0}

    def ust_sinir(kalan_sure, kalan):                   # kesirli knapsack (greedy): iyimser
        toplam = 0.0
        for j in oran_sirasi:
            if j in kalan:
                if maliyet[j] <= kalan_sure:
                    toplam += aday[j]["puan"]; kalan_sure -= maliyet[j]
                else:
                    return toplam + aday[j]["puan"] * max(kalan_sure, 0) / maliyet[j]
        return toplam

    def ara(onceki, t, sira, kalan, deger):
        sayac["dugum"] += 1
        if deger > en_iyi["deger"]:
            en_iyi.update(deger=deger, sira=list(sira))
        if deger + ust_sinir(bitis - t, kalan) <= en_iyi["deger"]:
            sayac["budama"] += 1                         # budama: bu daldan daha iyisi çıkamaz
            return
        for j in oran_sirasi:
            if j not in kalan:
                continue
            z = ziyaret(aday[j], t + (bas[j] if onceki is None else T[onceki][j]))
            if z is None or z[1] > bitis:
                continue
            sira.append(j); kalan.remove(j)
            ara(j, z[1], sira, kalan, deger + aday[j]["puan"] - (z[0] - t))   # özyineleme
            sira.pop(); kalan.add(j)                     # geri al (backtrack)

    ara(None, t0, [], set(range(n)), 0.0)
    return en_iyi["sira"], sayac

def gezi_planla(A, bolge, tarih, bas_dk, sure_saat):
    gun, saat = gun_tipi(tarih.weekday()), min(bas_dk // 60, 23)
    kosul_ayarla(gun, saat, "oto")
    acik = acik_yerler(bolge, tarih)
    kapali = sorted({y["ad"] for y in YERLER if y["bolge"] == bolge} - {y["ad"] for y in acik})
    aday = heapq.nlargest(GEZI_MAKS_ADAY, acik, key=lambda y: y["puan"])
    if not aday:
        return [], {}, kapali
    yerler = [_nokta(y) for y in aday]
    M = sure_matrisi([A] + yerler, gun, saat)            # rota bölümündeki süre matrisi (n Dijkstra)
    T = [row[1:] for row in M[1:]]; bas = M[0][1:]
    sira, sayac = gezi_backtracking(aday, T, bas, bas_dk, bas_dk + sure_saat * 60)
    cizelge, t, onceki = [], bas_dk, None
    for j in sira:
        varis = t + (bas[j] if onceki is None else T[onceki][j])
        g, c = ziyaret(aday[j], varis)
        cizelge.append((aday[j], varis, g, c)); t, onceki = c, j
    return cizelge, sayac, kapali

def gezi_sonucu(A, bolge, tarih, bas_dk, sure_saat):
    cizelge, sayac, kapali = gezi_planla(A, bolge, tarih, bas_dk, sure_saat)
    noktalar, cizgi, satir, onceki, t = [{"lat": A["lat"], "lon": A["lon"], "ad": A["name"], "ikon": "🟢"}], [], [], A, bas_dk
    etiket = []
    for no, (y, varis, g, c) in enumerate(cizelge, 1):
        etiket.append({"lat": y["lat"], "lon": y["lon"], "metin": no, "renk": "#FF6647"})
        cizgi.append({"c": [[onceki["lat"], onceki["lon"]], [y["lat"], y["lon"]]], "renk": "#22B8BF", "kesikli": True, "kalin": 4})
        bekle = f" · {g - varis:.0f} dk açılışı bekle" if g - varis >= 5 else ""
        satir.append(f'<li><b>{saat_yaz(g)}–{saat_yaz(c)}</b> {_e(y["ad"])}<div class="mu">yol {varis - t:.0f} dk{bekle}</div></li>')
        onceki, t = y, c
    bilgi = (f'<div class="bilgi"><b>🧳 {_e(bolge)}</b> · {tarih.day}.{tarih.month:02d} {GUN_ADLARI[tarih.weekday()]} · '
             f'{saat_yaz(bas_dk)}\'dan {sure_saat:g} saat · {_e(KOSUL["etiket"])}</div>'
             + (f'<div class="mu">Bugün kapalı: {_e(", ".join(kapali))}</div>' if kapali else ""))
    if not cizelge:
        return harita([], noktalar), bilgi + '<div class="bos">Bu sürede gezilecek yer çıkmadı. Süreyi uzatmayı deneyin.</div>'
    alt = (f'<div class="mu">Beta · backtracking {sayac["dugum"]:,} düğüm açtı, {sayac["budama"]:,} dalı budadı. '
           f'Saatler tahminidir; gitmeden kontrol edin.</div>')
    return harita(cizgi, noktalar, etiket), bilgi + f'<ol class="adim">{"".join(satir)}</ol>' + alt
''')

md(r'''
## Arayüz (Gradio)
Telefonda: Colab çıktısındaki `gradio.live` bağlantısı · Bilgisayarda: `python app.py` → `http://127.0.0.1:7860`.
**PWA:** tarayıcı menüsünden *Ana ekrana ekle* ile uygulama gibi kurulur. 📍 konum için https gerekir (gradio.live, Hugging Face).
''')
py(r'''
import gradio as gr

LOGO_GOMULU = ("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")
ASSETS = "assets" if os.path.isdir("assets") else "../gitgez/assets"
def _logo64():
    """Logo: assets/ klasöründen; yoksa (Colab) deftere gömülü küçük logo."""
    try:
        with open(f"{ASSETS}/logo_kucuk.png", "rb") as f:
            return "data:image/png;base64," + base64.b64encode(f.read()).decode()
    except OSError:
        return "data:image/png;base64," + LOGO_GOMULU

_YER_KAYDI = {}                                          # gösterilen her seçenek: etiket -> yer (hash tablosu)

def _kaydet(yerler):
    for p in yerler:
        _YER_KAYDI[p["label"]] = p
    return yerler

def ara(q):
    """Kutuya yazdıkça: sonuçlar açılır listeye, ilki seçili."""
    yerler = _kaydet(yer_ara(q)) if (q or "").strip() else []
    etiketler = [p["label"] for p in yerler]
    return gr.update(choices=etiketler, value=etiketler[0] if etiketler else None,
                     label="Seçilen yer" if etiketler else "Sonuç yok — farklı yazmayı deneyin")

def yer_kutusu(etiket, deger, gorunur=True, kalma=False):
    """Yazma kutusu + seçilen yer (açılır liste: sadece seçili görünür). kalma=True: ara durak için kalma süresi."""
    ilk = _kaydet(yer_ara(deger)) if deger else []
    k = None
    with gr.Group(visible=gorunur, elem_classes="yer") as grup:
        txt = gr.Textbox(label=etiket, value=deger, placeholder="Durak, adres veya mekân…", elem_classes="arama")
        sec = gr.Dropdown([p["label"] for p in ilk], value=ilk[0]["label"] if ilk else None, label="Seçilen yer",
                          show_label=False, container=False, elem_classes="secim")
        if kalma:
            k = gr.Dropdown(KALMA, value=0, label="Orada kalma")
    txt.input(ara, txt, sec, trigger_mode="always_last", show_progress="hidden")
    txt.submit(ara, txt, sec)
    return (grup, txt, sec, k) if kalma else (grup, txt, sec)

def _zaman(gun, saat):
    """'Şimdi' seçiliyse İstanbul saatine göre gün tipi, saat ve dakika."""
    if saat == -1:
        t = datetime.now(IST)
        return gun_tipi(t.weekday()), t.hour, t.minute
    return gun, int(saat), 0

def rota_ui(a, b, gun, saat, hava, kriter, kural, sirala, n_ara, *ara_kalma):
    A, B = _YER_KAYDI.get(a), _YER_KAYDI.get(b)
    if A is None or B is None:
        return "", '<div class="bos">Nereden ve nereye için bir yer yazıp listeden seçin.</div>'
    ara_sec, kalma = ara_kalma[:MAKS_ARA][:n_ara], ara_kalma[MAKS_ARA:][:n_ara]
    ara_yer = [_YER_KAYDI[x] for x in ara_sec if x in _YER_KAYDI]
    kalma = [int(k or 0) for x, k in zip(ara_sec, kalma) if x in _YER_KAYDI]
    gun, saat, dakika = _zaman(gun, saat)
    s = rota_bul(A, B, ara_yer, kalma, gun, saat, dakika, kriter, kural, hava, bool(sirala))
    return rota_sonucu(A, B, s, gun, saat * 60 + dakika)

def konumdan(latlon):
    try:
        lat, lon = map(float, latlon.split(","))
    except Exception:
        return gr.update(), gr.update(label="⚠ Konum alınamadı (tarayıcı izni ve https gerekir)")
    P = _kaydet([konum_yeri(lat, lon)])[0]
    return "📍 Konumum", gr.update(choices=[P["label"]], value=P["label"], label="Seçilen yer")

def degistir(a_txt, a, b_txt, b):
    return b_txt, gr.update(choices=[b] if b else [], value=b), a_txt, gr.update(choices=[a] if a else [], value=a)

def ara_sayisi(n, fark):
    n = max(0, min(MAKS_ARA, n + fark))
    return [n] + [gr.update(visible=i < n) for i in range(MAKS_ARA)] + [gr.update(visible=n >= 2)]

def kesfet_ui(mod, p, filtre, yaricap, bolge, tarih_s, bas, sure):
    P = _YER_KAYDI.get(p)
    if P is None:
        return "", '<div class="bos">Bir yer yazıp listeden seçin.</div>'
    if mod.startswith("🚻"):
        return tuvalet_sonucu(P, filtre)
    if mod.startswith("⛰️"):
        return yokus_sonucu(P, int(yaricap))
    return gezi_sonucu(P, bolge, date.fromisoformat(tarih_s), int(bas), float(sure))

_simdi = datetime.now(IST)
GUNLER = [("Hafta içi", "hi"), ("Cumartesi", "cmt"), ("Pazar", "paz")]
SAATLER = [("Şimdi", -1)] + [(f"{h:02d}:00", h) for h in range(24)]
ONCELIK = [("⏱ En hızlı", "süre"), ("🔁 Az aktarma", "aktarma"), ("🚶 Az yürüme", "yürüme")]
KURAL_SEC = [(v, k) for k, v in KURALLAR.items()]
HAVALAR = [("🌤 Otomatik", "oto"), ("☀️ Açık", "acik"), ("🌧 Yağmurlu", "yagmur"), ("❄️ Karlı", "kar"), ("🌬 Fırtınalı", "firtina")]
KALMA = [("kalma yok", 0), ("15 dk", 15), ("30 dk", 30), ("1 saat", 60), ("2 saat", 120)]
TARIHLER = [((_simdi.date() + timedelta(days=i)).strftime("%d.%m") + " " + GUN_ADLARI[(_simdi.date() + timedelta(days=i)).weekday()],
             (_simdi.date() + timedelta(days=i)).isoformat()) for i in range(14)]

CSS = """
:root{--gg-turkuaz:#22CED2;--gg-lacivert:#122546;--gg-mercan:#FF6647}
.gradio-container{max-width:1240px!important}
#ust{display:flex;align-items:center;gap:12px;padding:4px 2px 2px}
#ust img{width:46px;height:46px}#ust h1{margin:0;font-size:26px;font-weight:800;letter-spacing:-.5px}
#ust h1 span{color:var(--gg-mercan)}#ust p{margin:0;color:var(--body-text-color-subdued);font-size:13px}
.arama input,.arama textarea{font-size:16px!important}
.yer{border-radius:14px!important}
button.primary{background:var(--gg-mercan)!important;border:0!important;color:#fff!important;font-size:16px!important;min-height:46px}
button.kucuk{min-width:44px!important;font-size:18px!important}
.harita{width:100%;border:0;border-radius:16px;box-shadow:0 1px 3px rgba(0,0,0,.15)}
.bilgi{font-size:14px;margin:10px 2px 4px}.uyari{color:#c2410c;font-weight:600;font-size:14px;margin:2px}
.bos{padding:18px;color:var(--body-text-color-subdued)}
.kart{border:1px solid var(--border-color-primary);background:var(--block-background-fill);border-radius:16px;
      padding:14px 16px;margin:12px 0;box-shadow:0 1px 2px rgba(0,0,0,.06)}
.kart .ust{display:flex;align-items:center;gap:10px}
.kart .no{width:26px;height:26px;border-radius:50%;color:#fff;font-weight:700;display:flex;align-items:center;justify-content:center;flex:none}
.kart .rad{font-weight:700}.kart .saat{color:var(--body-text-color-subdued);font-size:14px}
.kart .sure{margin-left:auto;font-size:24px;font-weight:800}.kart .sure small{font-size:13px;font-weight:600}
.kart .ozet{margin:10px 0 6px;line-height:2.1}.kart .ozet .w{color:var(--body-text-color-subdued)}
.hat{color:#fff;border-radius:7px;padding:2px 8px;font-weight:700;white-space:nowrap;font-size:13.5px}
.mu{color:var(--body-text-color-subdued);font-size:13px}
.adim{margin:12px 0 0;padding-left:22px;line-height:1.65}.adim li{margin-bottom:9px}.adim li.son{list-style:none}
.bolum{margin-top:12px;font-weight:700;font-size:14px}.kal{margin:2px 0 0 22px;color:#c2410c;font-size:13.5px}
.cip{display:inline-block;border-radius:10px;padding:1px 9px;font-size:12px;background:var(--block-background-fill-secondary, #eef2f6);margin:2px 3px 0 0}
details{margin-top:8px}summary{cursor:pointer;color:var(--gg-turkuaz);font-weight:600}
.cipler .wrap{gap:6px!important}.cipler label{border-radius:999px!important;padding:7px 14px!important}
.cipler label.selected{background:var(--gg-lacivert)!important;color:#fff!important}
.cipler label.selected span{color:#fff!important}
footer{display:none!important}
.dugmeler{flex-wrap:nowrap!important;gap:6px!important}.dugmeler button{padding:6px 4px!important;font-size:13px!important}
.secim{margin-top:2px;border:1px solid var(--border-color-primary)!important;border-radius:10px!important;box-shadow:none!important}
@media (max-width:760px){.gradio-container{padding:6px!important}#ust h1{font-size:22px}.harita{height:300px!important}}
"""
KONUM_JS = """() => new Promise(res => { if(!navigator.geolocation){res(['']);return}
  navigator.geolocation.getCurrentPosition(p => res([p.coords.latitude + ',' + p.coords.longitude]), e => res(['']),
  {enableHighAccuracy:true, timeout:10000}); })"""

with gr.Blocks(title="GitGez") as demo:
    gr.HTML(f'<div id="ust"><img src="{_logo64()}" alt="GitGez logosu"><div><h1>Git<span>Gez</span></h1>'
            f'<p>İstanbul toplu taşıma rotası ve gezi planlayıcı</p></div></div>')
    with gr.Tab("🧭 Rota"):
        with gr.Row(equal_height=False):
            with gr.Column(scale=4, min_width=300):
                _, a_txt, a = yer_kutusu("Nereden", "Kadıköy")
                with gr.Row(elem_classes="dugmeler"):
                    konum = gr.Button("📍 Konum", size="sm", min_width=60)
                    ters = gr.Button("⇅ Değiştir", size="sm", min_width=60)
                    ekle = gr.Button("＋ Durak", size="sm", min_width=60)
                    sil = gr.Button("－ Durak", size="sm", min_width=60)
                n_ara = gr.State(0)
                ara_grp, ara_sec, ara_kal = [], [], []
                for i in range(MAKS_ARA):
                    g, _, s, k = yer_kutusu(f"{i + 1}. ara durak", "", gorunur=False, kalma=True)
                    ara_grp.append(g); ara_sec.append(s); ara_kal.append(k)
                sirala = gr.Checkbox(False, label="🔀 Ara durakların sırasını en kısa yap (Held-Karp)", visible=False)
                _, b_txt, b = yer_kutusu("Nereye", "Taksim")
                with gr.Row():
                    gun = gr.Dropdown(GUNLER, value=gun_tipi(_simdi.weekday()), label="Gün", min_width=120)
                    saat = gr.Dropdown(SAATLER, value=-1, label="Çıkış", min_width=100)
                    hava = gr.Dropdown(HAVALAR, value="oto", label="Hava", min_width=140)
                with gr.Accordion("Tercihler", open=False):
                    kriter = gr.Radio(ONCELIK, value="süre", label="Öncelik (sıralama)", elem_classes="cipler")
                    kural = gr.Radio(KURAL_SEC, value="normal", label="Yürüyüş kuralı (kesin)", elem_classes="cipler")
                bul = gr.Button("Rota bul", variant="primary")
            with gr.Column(scale=7):
                r_harita, r_kart = gr.HTML(), gr.HTML()
        konum_tmp = gr.Textbox(visible=False)
        konum.click(None, None, konum_tmp, js=KONUM_JS)
        konum_tmp.change(konumdan, konum_tmp, [a_txt, a])
        ters.click(degistir, [a_txt, a, b_txt, b], [a_txt, a, b_txt, b])
        ekle.click(lambda n: ara_sayisi(n, 1), n_ara, [n_ara] + ara_grp + [sirala])
        sil.click(lambda n: ara_sayisi(n, -1), n_ara, [n_ara] + ara_grp + [sirala])
        girdi = [a, b, gun, saat, hava, kriter, kural, sirala, n_ara] + ara_sec + ara_kal
        bul.click(rota_ui, girdi, [r_harita, r_kart])
        for c in (kriter, kural):
            c.change(rota_ui, girdi, [r_harita, r_kart])
    with gr.Tab("🔎 Keşfet"):
        with gr.Row(equal_height=False):
            with gr.Column(scale=4, min_width=300):
                mod = gr.Radio(["🚻 Tuvalet", "⛰️ Yokuş", "🧳 Gezi (beta)"], value="🚻 Tuvalet", show_label=False,
                               elem_classes="cipler")
                _, k_txt, k_yer = yer_kutusu("Nerede?", "Kadıköy")
                with gr.Group(visible=True) as g_tuv:
                    filtre = gr.CheckboxGroup(["Sadece aktif", "Bebek bakım odası", "İstasyonda"], value=["Sadece aktif"],
                                              show_label=False, elem_classes="cipler")
                with gr.Group(visible=False) as g_yok:
                    yaricap = gr.Slider(400, 1500, value=800, step=100, label="Çevre (m)")
                with gr.Group(visible=False) as g_gez:
                    bolge = gr.Dropdown(BOLGELER, value="Fatih", label="Gezilecek bölge")
                    with gr.Row():
                        g_tarih = gr.Dropdown(TARIHLER, value=TARIHLER[0][1], label="Gün")
                        g_bas = gr.Dropdown([(f"{h:02d}:00", h * 60) for h in range(8, 20)], value=10 * 60, label="Başlangıç")
                    g_sure = gr.Slider(2, 10, value=5, step=0.5, label="Kaç saatiniz var?")
                k_bul = gr.Button("Göster", variant="primary")
            with gr.Column(scale=7):
                k_harita, k_sonuc = gr.HTML(), gr.HTML()
        mod.change(lambda m: [gr.update(visible=m.startswith(x)) for x in ("🚻", "⛰️", "🧳")], mod, [g_tuv, g_yok, g_gez])
        k_girdi = [mod, k_yer, filtre, yaricap, bolge, g_tarih, g_bas, g_sure]
        k_bul.click(kesfet_ui, k_girdi, [k_harita, k_sonuc])
        mod.change(kesfet_ui, k_girdi, [k_harita, k_sonuc])
    demo.load(rota_ui, girdi, [r_harita, r_kart])

TEMA = gr.themes.Soft(primary_hue="teal", neutral_hue="slate", radius_size="lg",
                      font=[gr.themes.GoogleFont("Inter"), "Arial", "sans-serif"]).set(
    block_label_background_fill="transparent", block_label_background_fill_dark="transparent",
    block_title_background_fill="transparent", block_title_background_fill_dark="transparent",
    block_title_text_color="#4A5568", block_title_text_color_dark="#C3CEDD",
    block_label_text_color="#4A5568", block_label_text_color_dark="#C3CEDD")
if __name__ == "__main__" and os.environ.get("ROTA_NO_LAUNCH") != "1":
    try:
        import google.colab  # noqa: F401
        colabda = True
    except ImportError:
        colabda = False
    ikon = f"{ASSETS}/favicon.png"
    demo.launch(share=colabda, pwa=True, favicon_path=ikon if os.path.exists(ikon) else None, theme=TEMA, css=CSS)
''')

md("## Testler (app.py'ye girmez)")
py(r'''
import random

def run_tests():
    gecti = []
    def ok(ad, kosul_):
        assert kosul_, ad
        gecti.append(ad)
    kosul_ayarla("hi", 8, "acik", trafik=False)
    # 1) Küçük graf, bilinen cevaplar: en hızlı / az aktarma / yasaklı hat
    adj = {"A": [(("x", 0), 2, "board", "x"), (("y", 0), 1, "board", "y")],
           ("x", 0): [(("x", 1), 10, "ride", "x")], ("x", 1): [("B", 0, "alight", "x")],
           ("y", 0): [(("y", 1), 3, "ride", "y")], ("y", 1): [("C", 0, "alight", "y")],
           "C": [(("z", 0), 1, "board", "z")], ("z", 0): [(("z", 1), 3, "ride", "z")], ("z", 1): [("B", 0, "alight", "z")]}
    bos = type("W", (), {"get": lambda self, s, d=(): ()})()
    c, p, _ = dijkstra(adj, {"A": 0}, {"B": 0}, "time", bos); ok("en hızlı = 8 dk (y + z)", round(c[0]) == 8)
    c, p, _ = dijkstra(adj, {"A": 0}, {"B": 0}, "transfers", bos); ok("az aktarma = 1 biniş (x)", c[0] == 1)
    c, p, _ = dijkstra(adj, {"A": 0}, {"B": 0}, "time", bos, frozenset({"z"})); ok("yasaklı hat kullanılmaz", round(c[0]) == 12)
    # 2) networkx ile karşılaştırma (yürümesiz raylı ağ, kurallar devre dışı kalacak şekilde)
    try:
        import networkx as nx
        g_adj, _ = get_graph("hi", 8)
        G = nx.DiGraph()
        for u, es in g_adj.items():
            for v, m, kind, _ in es:
                if not (isinstance(u, str) and u.startswith("B")) and not (isinstance(v, str) and v.startswith("B")):
                    G.add_edge(u, v, weight=m)
        sub = {u: [e for e in es if not (isinstance(e[0], str) and e[0].startswith("B"))] for u, es in g_adj.items()
               if not (isinstance(u, str) and u.startswith("B"))}
        rs = random.Random(1); duraklar = [s for s in G.nodes if isinstance(s, str)]
        esit = denenen = 0
        while denenen < 15:                              # arasında yol olan 15 rastgele raylı/vapur durak çifti
            s, t = rs.sample(duraklar, 2)
            try:
                d_nx = nx.dijkstra_path_length(G, s, t)
            except nx.NetworkXNoPath:
                continue
            denenen += 1
            c, _, _ = dijkstra(sub, {s: 0}, {t: 0}, "time", bos)
            esit += c is not None and abs(c[0] - d_nx) < 1e-6
        ok(f"Dijkstra = networkx ({esit}/15 rastgele rota)", esit == 15)
    except ImportError:
        print("(networkx yok: karşılaştırma atlandı)")
    # 3) Gerçek rotalar: kurallar, gece, alternatif farklılığı, zaman çizelgesi
    K, T_ = yer_ara("Kadıköy")[0], yer_ara("Taksim")[0]
    s = rota_bul(K, T_, gun="hi", saat=8, kriter="süre", kural="normal", hava="acik")
    R = s["rotalar"]
    ok("rota bulundu, en fazla 3", 1 <= len(R) <= 3)
    for r in R:
        tur = [L["type"] for L in r["legs"]]
        ok("iki yürüme üst üste yok", all(not (a == b == "walk") for a, b in zip(tur, tur[1:])))
        ok("zaman çizelgesi artan", all(L["bit"] >= L["bas"] for L in r["legs"]) and r["t1"] >= r["t0"])
    if len(R) > 1:
        ok("alternatif farklı hatlarla", set(L["line"] for L in R[0]["legs"] if L["type"] == "ride")
           .isdisjoint(L["line"] for L in R[1]["legs"] if L["type"] == "ride"))
    gece = rota_bul(K, T_, gun="hi", saat=3, kriter="süre", hava="acik")["rotalar"]
    ok("03:00'te metro yok", gece and all(lines[L["line"]]["mode"] != "Metro" for L in gece[0]["legs"] if L["type"] == "ride"))
    gv = rota_bul(K, yer_ara("Karaköy")[0], gun="cmt", saat=2, dakika=10, hava="acik")["rotalar"]
    ok("gece 02:10'da seferi olmayan vapur önerilmez", all(not (lines[L["line"]]["mode"] == "Vapur" and not L["tarife"])
                                                           for r in gv for L in r["legs"] if L["type"] == "ride"))
    # 4) Hava: yağmurda yürüme uzar, fırtınada vapur yok
    U, Bj = yer_ara("Üsküdar")[0], yer_ara("Beşiktaş")[0]
    acik = rota_bul(U, Bj, gun="hi", saat=8, hava="acik")["rotalar"]
    yag = rota_bul(U, Bj, gun="hi", saat=8, hava="yagmur")["rotalar"]
    ok("yağmurda yürüme daha uzun", yag[0]["oz"]["walk"] > acik[0]["oz"]["walk"])
    firt = rota_bul(U, Bj, gun="hi", saat=8, hava="firtina")["rotalar"]
    ok("fırtınada vapur yok", all(lines[L["line"]]["mode"] != "Vapur" for r in firt for L in r["legs"] if L["type"] == "ride"))
    # 5) Trafik sadece otobüsü etkiler
    kosul_ayarla("hi", 18, "acik", trafik=True)
    bus = next(l for l in UYELER if lines[l]["mode"] == "Otobüs" and len(line_stops[l]) > 10)
    met = next(l for l in UYELER if lines[l]["mode"] == "Metro")
    ok("metro süresi trafikten bağımsız", ride_dk(met, 0, "hi", 18) == line_stops[met][1][2])
    ok("otobüs çarpanı 0,7–2,0", 0.7 <= trafik_carpani(bus, 0, "hi", 18) <= 2.0)
    kosul_ayarla("hi", 8, "acik", trafik=False)
    # 6) Yürüyüş kuralı: engelsiz bağlantılarda yokuş ≤ %8
    ok("engelsiz: kullanılan bağlantılarda en dik ≤ %8", float(np.max(_yz["engel_maxup"][WALKS["engel"].uygun])) <= 8)
    ok("engelsiz: sokak grafında %8 üstü ve merdiven yok", float(np.max(np.where(np.isfinite(E_W["engel"]), _s["maxup"], 0))) <= 8)
    # 7) Held-Karp = kaba kuvvet (rastgele matrisler)
    for n in (4, 5, 6, 7):
        rs = random.Random(n)
        M = [[0 if i == j else rs.randint(1, 60) for j in range(n)] for i in range(n)]
        hk, sira = held_karp(M)
        kk = min(sum(M[a][b] for a, b in zip([0, *p, n - 1], [*p, n - 1])) for p in itertools.permutations(range(1, n - 1)))
        ok(f"Held-Karp = kaba kuvvet (n={n})", hk == kk and sira[0] == 0 and sira[-1] == n - 1)
    # 8) Ara duraklı rota
    s = rota_bul(K, T_, [yer_ara("Karaköy")[0]], [30], gun="hi", saat=10, hava="acik")
    ok("ara duraklı rota: 2 bacak + 30 dk kalma", len(s["rotalar"][0]["bacaklar"]) == 2 and s["rotalar"][0]["bacaklar"][0]["kalma"] == 30)
    # 9) Kalkış saatleri: sıralı ve istenen saatten sonra
    L = next(L for L in R[0]["legs"] if L["type"] == "ride")
    g = gecisler(L, "hi", 8, 8 * 60)
    ok("kalkış saatleri sıralı ve sonra", g == sorted(g) and all(x >= 8 * 60 for x in g))
    # 10) Gezi: backtracking = kaba kuvvet (küçük örnek)
    aday = acik_yerler("Beyoğlu", date(2026, 12, 2))[:6]
    yerler = [_nokta(y) for y in aday]
    M = sure_matrisi([T_] + yerler, "hi", 10)
    Tm = [row[1:] for row in M[1:]]; bas = M[0][1:]
    sira, _ = gezi_backtracking(aday, Tm, bas, 600, 600 + 240)
    def deger(sr):
        t, v, o = 600, 0.0, None
        for j in sr:
            z = ziyaret(aday[j], t + (bas[j] if o is None else Tm[o][j]))
            if z is None or z[1] > 840:
                return None
            v += aday[j]["puan"] - (z[0] - t); t, o = z[1], j
        return v
    en_iyi = max((deger(p) for k in range(len(aday) + 1) for p in itertools.permutations(range(len(aday)), k)
                  if deger(p) is not None), default=0)
    ok("gezi: backtracking = kaba kuvvet", abs(deger(sira) - en_iyi) < 1e-6)
    # 11) Kontroller
    ok("İstanbul dışı mesajı", "dışında" in rota_bul(K, konum_yeri(39.9, 32.8))["mesaj"])
    ok("aynı yer mesajı", "Aynı yer" in rota_bul(K, dict(K, label="kopya"))["mesaj"])
    ok("tuvalet: en yakınlar sıralı", [d for d, _ in yakin_tuvaletler(41.0, 29.0)] == sorted(d for d, _ in yakin_tuvaletler(41.0, 29.0)))
    print(f"{len(gecti)} test geçti ✅")

run_tests()
''')

nb = nbformat.v4.new_notebook()
nb.metadata = {"kernelspec": {"name": "python3", "display_name": "Python 3"}, "language_info": {"name": "python"}}
nb.cells = [nbformat.v4.new_markdown_cell(s) if t == "md" else nbformat.v4.new_code_cell(s) for t, s in C]
nbformat.write(nb, sys.argv[1])
print("ok", len(nb.cells), "hücre,", sum(s.count("\n") + 1 for t, s in C if t == "py"), "satır kod")
