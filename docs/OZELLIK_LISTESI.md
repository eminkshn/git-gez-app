# Nihai sürüm için özellik listesi
Kaynaklar: **S** = sade (`sade/`), **A** = ayrıntılı (`yokus-gezi/`), **B** = arkadaşın sürümü (`taslak/ates_le_barut_ahh.ipynb`).
İstediklerini `[x]` yap; birleştirme buna göre yapılır. Not sütunu öneri/uyarıdır.

## Rota
| İstiyor musun? | Özellik | Nerede | Not |
|---|---|---|---|
| [ ] | En iyi rota + **1 alternatif** (hatları yasakla, tekrar ara) | S | Sunum bunu anlatıyor |
| [ ] | **6'ya kadar alternatif** + A* + eleme kuralları | A, B | Daha çok seçenek, daha karmaşık kod |
| [ ] | Sıralama: en hızlı / az aktarma / az yürüme | S, A, B | |
| [ ] | + "az yokuş" sıralaması | A, B | |
| [ ] | Yürüyüş profilleri: normal / dik yokuştan kaçın / ♿ engelsiz | A, B | Engelli kullanıcılar için anlamlı |
| [ ] | **Çok duraklı rota** (10 durağa kadar, kalma süresi) | B | |
| [ ] | ↳ Sırayı en kısa yap (**Held-Karp**, dinamik programlama) | B | Sunuma eklenmeyecek (karar verildi) |
| [ ] | Durakta **yaklaşık kalkış saatleri** ("08:12, 08:20, 08:28") | B | Saatlik sefer sayısından tahmin |
| [ ] | Gün seçimi: **gerçek tarih** ("28 Kas Cmt") | B | Gün tipine göre daha doğal; hava tahmini de o güne bakar |
| [ ] | Gün seçimi: gün tipi (hafta içi / cmt / paz) | S, A | |
| [ ] | Yol üstündeki tuvaletler (rota kartında) | A, B | |
| [ ] | 📍 Konumumdan başla (tarayıcı konumu) | A, B | Telefonda/PWA'da çok işe yarar |
| [ ] | ⇅ Nereden/nereye değiştir düğmesi | A, B | |
| [ ] | İstanbul dışı / aynı yer (50 m) kontrolü | B | Küçük ama hatayı önler |

## Hava ve trafik
| İstiyor musun? | Özellik | Nerede | Not |
|---|---|---|---|
| [ ] | **Trafik** (İBB saatlik, Ocak 2025, otobüs süreleri) | S, A | B'de yok |
| [ ] | Hava: yağmur/kar → yürüme uzar, fırtına → vapur yok | S, A, B | Eşikler sürümler arasında biraz farklı (yağmur ×1,15 / ×1,12; fırtına 70 / 65 km/sa) |
| [ ] | Hava metni ayrıntılı ("Parçalı bulutlu · 14 °C · yağış olasılığı %40") + hissedilen sıcaklık uyarısı | B | |

## Diğer sekmeler
| İstiyor musun? | Özellik | Nerede | Not |
|---|---|---|---|
| [ ] | 🚻 Tuvalet: en yakın 5 | S | |
| [ ] | 🚻 Tuvalet + filtreler (aktif, bakım odası, istasyonda) | A, B | |
| [ ] | ⛰️ Yokuş haritası sekmesi | A, B | Sade'de kaldırıldı |
| [ ] | 🧳 Gezi (beta): tek plan | S | |
| [ ] | 🧳 Gezi: iki plan, dönüş noktası, Müzekart, tempo, kesişme yasağı | A, B | Daha çok kural, daha karmaşık |

## Arayüz
| İstiyor musun? | Özellik | Nerede | Not |
|---|---|---|---|
| [ ] | Yer seçimi **açılır liste** (sadece seçili görünür) | S | Foto 1'deki istek |
| [ ] | Harita üstte, **adım adım tarif altta** (sıkışmaz) | S | Foto 2'deki istek |
| [ ] | Harita + kartlar yan yana tek pencerede, karta tıklayınca haritada seçilir | A, B | Masaüstünde güzel, telefonda sıkışık |
| [ ] | Koyu tema uyumu | S, A, B | |
| [ ] | **PWA** (telefona "uygulama" gibi eklenir, tam ekran açılır) | yeni | Gradio 6 destekliyor: `demo.launch(pwa=True)`. Ama uygulama bir sunucuda çalışmalı (bkz. aşağı) |
| [ ] | Daha gelişmiş arayüz (Gradio yerine özel web sayfası) | yeni | Büyük iş; aşağıda |

## Kod ve test
| İstiyor musun? | Özellik | Nerede | Not |
|---|---|---|---|
| [ ] | Testler ve ölçümler defterde | A, B | Sade'de yok (sunum için sade tutuldu) |
| [ ] | Açıklama satırları, kısa kod | S | |

---

## PWA ve gelişmiş arayüz hakkında
- **PWA** = web sitesinin telefona "Ana ekrana ekle" ile uygulama gibi kurulması (simge, tam ekran, mağaza yok).
  Gradio bunu tek parametreyle açıyor. Ama telefon uygulamaya **internetten** ulaşmalı:
  laptop açıkken `gradio.live` bağlantısı (72 saat) ya da sürekli açık bir sunucu (Hugging Face Spaces, ücretsiz).
  Yani PWA ≈ "Hugging Face'e koy + `pwa=True`".
- **Daha gelişmiş arayüz:** iki yol var.
  1. **Gradio'da kalmak** (kolay): özel CSS, daha iyi düzen, harita ve kartların etkileşimi. Kod Python'da kalır.
  2. **Ayrı web arayüzü** (zor ama en esnek): Python tarafı bir API olur (FastAPI), arayüz HTML/JavaScript ile baştan
     yazılır (telefon için tasarlanmış, Google Maps benzeri). PWA en iyi bu yolla olur. Bu, `SONRAKI_ADIMLAR.md`'deki
     "backend'li mobil uygulama"nın ilk adımıdır.
