# GitGez — nihai sürüm

Sade sürümün üstüne seçilen özellikler (bkz. `docs/GitGez_ozellik_secimi.pdf`) ve ekip arkadaşının sürümünden çok duraklı rota + Held-Karp.

## Çalıştırma
- **Bilgisayar:** bu klasörde `pip install -r requirements.txt`, sonra `python app.py` → `http://127.0.0.1:7860`
  (veri: `../yokus-gezi/gitgez_veri.zip`, kendisi bulur).
- **Colab:** `gitgez.ipynb` + `gitgez_veri.zip` → *Tümünü çalıştır*. En sondaki hücre testleri çalıştırır (30 test).
- **Telefon / PWA:** tarayıcıda açıp menüden *Ana ekrana ekle*. 📍 konum için bağlantı https olmalı
  (Colab'ın `gradio.live` bağlantısı ya da Hugging Face). Kendi bilgisayarında `localhost` da olur.

`app.py` defterden üretilir: `python tools/build_gitgez.py gitgez/gitgez.ipynb` → `python tools/export_app.py gitgez/gitgez.ipynb gitgez/app.py`

## Neler var
| | |
|---|---|
| **Rota** | En iyi + en fazla 2 alternatif (hatları yasakla, Dijkstra'yı tekrar çalıştır; en iyisinden en fazla 30 dk uzun) |
| **Ara durak** | ＋ Durak ile 4'e kadar; her durakta kalma süresi; "sırayı en kısa yap" → Held-Karp (dinamik programlama) |
| **Öncelik** (sıralama) | En hızlı · Az aktarma · Az yürüme |
| **Yürüyüş kuralı** (kesin) | Kural yok · Dik yokuş yok (%18 üstü) · ♿ Engelsiz (%8 üstü ve merdiven yok) |
| **Kalkış saatleri** | GTFS'teki gerçek sefer saatlerinden; rota bu saatlerle zamanlanır. Raylı/vapur: tarife; otobüs: ≈ (yolculuk tahmini) |
| **Hava / trafik** | Open-Meteo tahmini (yağmur, kar, fırtına → vapur yok) · İBB saatlik trafik (Ocak 2025), sadece otobüs |
| **Konum** | 📍 Konum düğmesi: tarayıcı konumu "Nereden" olur |
| **Kontroller** | İstanbul dışı, aynı yer (50 m), seferi olmayan hat (ör. gece vapuru) elenir |
| **Keşfet** | 🚻 en yakın tuvaletler (filtre çipleri) · ⛰️ çevredeki dik sokaklar · 🧳 gezi planı (beta) |
