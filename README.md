# CORNERSTATS

Açık veriyle çalışan, tamamen yerel korner analiz terminali. API anahtarı, ücretli
servis, üyelik, çerez veya demo veri kullanmaz. Veri, `oladeeayo/open-matchday`
 deposundaki gerçek sezon CSV'lerinden gelir; her sayı SQLite'tan hesaplanır.

> Bu proje bilgilendirme amaçlıdır. Geçmiş istatistikler gelecek maçlar için
> garanti değildir; bahis tavsiyesi değildir.

---

## Hızlı başlangıç

**Windows'ta tek adım:** `baslat.bat` dosyasına çift tıklayın.

Script sırasıyla:

1. Python 3.9+ sürümünü bulur (`py -3` veya `python`).
2. `data`, `cache`, `cache\raw`, `logs`, `assets` klasörlerini hazırlar.
3. Açık kaynak CSV'lerini koşullu HTTP isteğiyle kontrol eder; değişmeyen
   dosyaları yeniden indirmez.
4. CSV'leri SQLite'a aktarır ve `data/matches.json`, `data/fixtures.json`
   dosyalarını üretir.
5. 37 otomatik testi gerçek veriyle çalıştırır ve `data/test_report.json` yazar.
6. Walk-forward geri test raporunu üretir ve güncel test sonucunu rapora gömer.
7. Yerel sunucuyu başlatır ve tarayıcıyı açar.

Varsayılan adres: **http://127.0.0.1:8877**. Port doluysa sunucu sıradaki boş
portu dener ve konsola gerçek adresi yazar. Kapatmak için sunucu penceresinde
`Ctrl+C` kullanın.

### Manuel çalıştırma

```bat
python scraper.py
python ingest.py
python test_cornerstats.py
python analytics.py --report
python server.py
```

Kurulum gerekmez: yalnızca Python standart kütüphanesi kullanılır. `pip install`
adımı yoktur.

### Cloudflare Tunnel ile yayınlama

`baslat.bat` ile yerel sunucu açıkken ikinci bir pencerede `tunel.bat` çalıştırın.
Cloudflare `https://<rastgele>.trycloudflare.com` adresi üretir; bu adres
internetten erişilebilir ve API dahil tüm sayfalar çalışır.

- `cloudflared` kurulu olmalıdır; eksikse script indirme adresini gösterir.
- Bilgisayar ve yerel sunucu açık kalmalıdır.
- Adres her `tunel.bat` başlatmasında değişir; sabit adres değildir.
- Quick Tunnel'ın uptime garantisi yoktur; demo ve önizleme içindir.
- Kalıcı yayın için adlandırılmış tünel + alan adı ya da backend'in
  Cloudflare Workers/D1'e taşınması gerekir.
- Uygulama gizli anahtar veya kullanıcı hesabı içermediği için tünel adresi
  paylaşılabilir; yine de herkese açık bir önizleme olduğunu unutmayın.

---

## Özellikler

- Neon 3D cam panelli, masaüstü ve mobil uyumlu arayüz.
- 14 menü: Genel Bakış, Günlük Bülten, Korner Ligi (Genel / İç Saha /
  Deplasman), İç Saha Top List, Deplasman Top List, Potansiyel, 8.5 Üst,
  7.5 Üst, İlk Yarı, Kart, Gol + Korner + Kart, Trendler, Başarı, Veri
  Kaynakları.
- Lig, eşik (3–8 korner) ve tarih filtreleri; global takım/maç arama.
- Sıralanabilir, filtrelenebilir, sayfalanabilir tablolar.
- Takım ve maç detay pencereleri: saha kırılımı, son maçlar, kart profili,
  trendler, potansiyel analiz ve kaynak bağlantısı.
- Karanlık tema, SVG ikonlar, harici CDN veya web fontu yok.
- Logolu takım rozeti yerine takım adından türetilen deterministik baş harf
  rozetleri kullanılır; logo verisi uydurulmaz.
- Kaynakta olmayan diziliş, sakatlık, hakem ve ilk yarı korner bilgisi boş
  gösterilir. Bu alanlar için tahmin üretilmez.

---

## Gerçek veri özeti

Son doğrulanmış derleme: **11 Aralık 2026** (veri derlemesi: 10 Aralık 2026).

| Metrik | Değer |
|---|---:|
| Lig | 101 |
| CSV dosyası | 202 (101 sonuç + 101 fikstür) |
| CSV önbellek boyutu | 1.627.486 bayt (≈ 1,55 MiB) |
| Veritabanındaki takım | 2.803 |
| Bitmiş maç | 14.144 |
| Korner verisi olan maç | 2.623 |
| Kart verisi olan maç | 2.623 |
| İlk yarı korneri olan maç | 0 |
| Bugün ve sonrası fikstür | 8.827 |
| Korner verisi olmayan maç | 11.521 |
| 0–0 kornerli maç | 1 |
| Korner invariant ihlali | 0 |
| Ayrıştırma hatası | 0 |
| Kaynak log kaydı | 203 (202 CSV + 1 build_summary) |

Son çalıştırma 203 koşullu istek gönderdi ve 203'ü de `304 Not Modified`
döndü; bu nedenle son turun indirme sayaçları `0` bayt gösterir. Tablodaki
1.627.486 bayt, `cache/raw` altındaki doğrulanmış CSV'lerin toplam boyutudur.
İlk tam indirme ile sonraki koşullu kontrol birbirinden farklıdır; sıfır bayt
bir hata değildir.

Arayüzde tabloya giren **338 takım** yeterli korner örneklemine sahiptir.
Diğer takımlar fikstürde veya kornersiz maçlarda bulunur; ortalamaya dahil
edilmezler.

### Walk-forward geri test

Her tahmin yalnızca o maçtan **önce** oynanmış saha maçlarıyla üretilir. Aynı
günün sonuçları tahmine sızdırılmaz; gün sonunda geçmiş güncellenir. Bir takımın
en az 3 iç saha, diğerinin en az 3 deplasman geçmişi yoksa tahmin üretilmez.

| Model | Tahmin | Doğru | İsabet |
|---|---:|---:|---:|
| 8.5 üst | 1.580 | 1.002 | %63,4 |
| 7.5 üst | 1.580 | 1.203 | %76,1 |
| Ev sahibi 4+ korner | 1.580 | 1.074 | %68,0 |

8.5 modeli için ortalama mutlak hata **2,87 korner**'dir. Bu sonuçlar geçmişe
dönük doğrulamadır; gelecek maçlar için olasılık veya garanti değildir.

---

## Veri kaynağı ve lisans

- **Ana kaynak:** <https://github.com/oladeeayo/open-matchday>
- **Ham CSV:** `https://raw.githubusercontent.com/oladeeayo/open-matchday/master/data/`
- **Lisans notu:** open-matchday derlemesi bilgilendirme ve ticari olmayan
  kullanım için ücretsizdir; atıf zorunludur. Sağlayıcı hakları kendi
  sağlayıcılarında kalır (football-data.co.uk, ESPN, Soccerway, OpenLigaDB,
  fixturedownload, FotMob).
- **İkinci kaynak:** `openfootball/football.json` yalnızca fikstürü hiç
  olmayan büyük liglerde eksik tamamlama için opsiyonel olarak denenir. Bu
  derlemede hiçbir lig için zorunlu kalmamıştır; bulunamazsa veri uydurulmaz.

FotMob, NowGoal ve Sportradar **varsayılan motora bağlı değildir**:

- FotMob: otomatik erişim izni belirsiz.
- NowGoal: HTML görüntüleme, scraping izni anlamına gelmez.
- Sportradar: resmi API anahtarı/lisans gerektirir.

Kaynak logları `data/data_source_logs.json`, indirilen ham dosyalar
`cache/raw/<lig>/` altında tutulur.

---

## Scraper politikası

- **Koşullu istek:** `ETag` / `If-None-Match` ve `Last-Modified` /
  `If-Modified-Since`. `304 Not Modified` yanıtında mevcut dosya korunur.
- **401 / 403:** kaynak anında durdurulur (`SourceBlocked`). Mevcut geçerli
  veri silinmez; sonraki çalıştırmada da kaynak denenmez.
- **429:** `Retry-After` başlığına uyulur (1–120 saniye), bir kez tekrar
  denenir; sürerse çalıştırma hata verir.
- **404:** dosya yok kabul edilir; varsa önceki geçerli kopya korunur.
- **Nazik aralık:** aynı hosta ardışık istekler arasında en az 0,35 saniye.
- **Doğrulama:** UTF-8 BOM, zorunlu sütunlar ve HTML olmayan içerik kontrol
  edilir. Geçersiz yanıt geçerli dosyanın üzerine yazılmaz; önce geçici dosya
  yazılır, sonra atomik olarak taşınır.
- **Kimlik bilgisi yok:** API anahtarı, çerez, token, proxy, gizli imza veya
  oturum açma kullanılmaz. `User-Agent` yalnızca proje adını ve açık kaynak
  atfını taşır.

---

## Veri modeli ve dürüstlük kuralları

- Ham CSV'ler UTF-8 BOM'ludur; `utf-8-sig` ile okunur.
- `NULL` ile `0` birbirinden ayrılır. Korner alanı olmayan maç `NULL` kalır;
  `0` yalnızca gerçekten sıfır korner oynandığında kullanılır.
- Bir maçta korner alanlarından biri dolu, diğeri boş olamaz; test bunu
  doğrular.
- İlk yarı korner sütunları kaynakta bu sezon tamamen boştur (0/14.144).
  İlk Yarı sayfası bu yüzden dürüst boş durumu gösterir; değer üretmez.
- Diziliş, oyuncu, sakatlık ve hakem verisi açık kaynakta yoktur; ilgili
  alanlar “kaynak sağlamıyor” notuyla boş bırakılır.
- Bitmiş maçlar için potansiyel analizi üretilmez; yalnızca gerçek sonuç
  gösterilir.
- Gelecek tarihli “bitmiş” maç veya geçmiş tarihli fikstür kabul edilmez.
- Aynı maç kimliği deterministik SHA-1 kısaltmasıdır; mükerrer maç yoktur.

### Potansiyel puanı

İki takımın iç saha/deplasman korner ortalamaları ve karşılıklı rakip
ortalamaları birleştirilir:

```text
beklenen_ev   = (ev_kazandığı + rakip_deplasmanda_verdiği) / 2
beklenen_dep  = (dep_kazandığı + rakip_evde_verdiği) / 2
beklenen_toplam = beklenen_ev + beklenen_dep
potansiyel_puan = clamp((beklenen_toplam - 4) / 9 * 100, 0, 100)
```

- 0–100 ölçeğindedir; **olasılık değildir** ve garanti anlamına gelmez.
- Örneklem 8+ ise “Yüksek”, 4+ ise “Orta”, altındaysa “Düşük” güven etiketi
  kullanılır.
- İlk yarı beklentisi kaynakta veri olmadığı için her zaman `NULL`'dır.
- Potansiyel puanı yalnızca fikstürlerde hesaplanır; bitmiş maçlarda
  gösterilmez.

---

## Dosya yapısı

```text
Cornerstats/
├─ baslat.bat            # tek tıkla kurulum + indirme + test + sunucu
├─ tunel.bat             # çalışan sunucuyu Cloudflare Tunnel ile yayınlar
├─ scraper.py            # koşullu CSV indirici, önbellek ve kaynak logu
├─ ingest.py             # CSV -> SQLite, matches.json / fixtures.json
├─ database.py           # şema, bağlantı, lig ülke eşlemesi
├─ analytics.py          # tüm istatistikler, potansiyel, walk-forward test
├─ server.py             # standart kütüphane HTTP API + statik sunucu
├─ index.html            # tek sayfa uygulama kabuğu
├─ assets/
│  ├─ app.js             # sayfalar, tablolar, grafikler, modallar, arama
│  └─ style.css          # neon 3D cam tasarım sistemi
├─ test_cornerstats.py   # 37 otomatik test
├─ data/
│  ├─ cornerstats.db     # SQLite veritabanı
│  ├─ matches.json       # bitmiş maç dışa aktarımı
│  ├─ fixtures.json      # fikstür dışa aktarımı
│  ├─ data_source_logs.json
│  ├─ quality_report.json
│  ├─ analytics_report.json
│  └─ test_report.json
├─ cache/
│  ├─ raw/<lig>/*.csv    # 202 gerçek CSV
│  ├─ build_summary.json
│  └─ http_meta.json     # ETag / Last-Modified / sha256
└─ logs/                 # scraper çalışma logları
```

---

## API

Sunucu yalnızca `127.0.0.1` üzerinde dinler. Tüm yanıtlar JSON'dur; API
anahtarı gerekmez.

| Uç | Açıklama |
|---|---|
| `GET /api/health` | Sağlık, sezon, lig sayısı |
| `GET /api/bootstrap` | Ligler, tarihler, sayaçlar, son güncelleme |
| `GET /api/overview?league=&threshold=` | Genel bakış KPI ve tabloları |
| `GET /api/table?scope=overall\|home\|away&league=&threshold=` | Korner Ligi |
| `GET /api/toplist?scope=home\|away&league=&threshold=&limit=` | Top list |
| `GET /api/daily?date=YYYY-MM-DD&league=&threshold=` | Günlük bülten |
| `GET /api/potential?league=&threshold=&limit=` | Potansiyel fikstürler |
| `GET /api/over?line=8.5\|7.5&league=&threshold=&limit=` | Üst model |
| `GET /api/first-half?league=&threshold=` | İlk yarı (kapsam yoksa boş) |
| `GET /api/cards?league=&threshold=` | Kart analizi |
| `GET /api/combos?league=&threshold=&limit=` | Gol + korner + kart |
| `GET /api/trends?league=&threshold=&limit=` | Trendler |
| `GET /api/performance` | Walk-forward doğrulama ve kalibrasyon |
| `GET /api/team?folder=&name=&threshold=` | Takım detayı |
| `GET /api/match?id=&threshold=` | Maç detayı |
| `GET /api/sources` | Kaynak, lisans, kalite ve indirme kayıtları |
| `GET /api/search?q=&league=` | Takım ve yaklaşan maç arama |

`threshold` 3–8 arasındadır. Geçersiz parametreler `400`, bilinmeyen uç veya
kayıt `404` döndürür. Statik dosyalar `Cache-Control: no-cache`, API yanıtları
`Cache-Control: no-store` ile sunulur.

---

## Testler

```bat
python test_cornerstats.py
```

37 test, gerçek veritabanı ve gerçek CSV'ler üzerinde çalışır. Rapor:
`data/test_report.json`.

| Grup | Kapsam |
|---|---|
| `TestRealData` | Şema, lig/maç/takım sayıları, NULL–0 ayrımı, gol/korner invariantları, JSON dışa aktarımları, kalite raporu, kaynak logu, 202 CSV'nin bütünlüğü |
| `TestParsingAndHelpers` | `parse_int`, `parse_date`, `match_id`, UTF-8 BOM, ülke eşlemesi, NULL koruyan matematik |
| `TestAnalytics` | Tablo matematiği, saha kırılımı, 8.5/7.5 modelleri, potansiyel sınırları, ilk yarı boş durumu, performans pencereleri, **veri sızıntısı olmayan** walk-forward, takım/maç detayı, günlük bülten, kaynak politikası |
| `TestScraperPolicy` | Yerel sahte sunucuyla `304`, `403` bloklama, `429 Retry-After`, kimlik bilgisi göndermeme, CSV doğrulama |
| `TestHttpServer` | Statik dosyalar, 14 API ucu, 400/403/404, arama, güvenlik başlıkları |

Son çalıştırma: **37/37 geçti, %100, 9,8 saniye** (Python 3.15.2).

Testlerden biri walk-forward tahminini bağımsız olarak yeniden hesaplar ve
yalnızca tahmin tarihinden **önceki** saha maçlarının kullanıldığını doğrular.
Bu, veri sızıntısına karşı regresyon testidir.

---

## Sorun giderme

**Python bulunamadı**
: Python 3.9+ kurun ve kurulumda “Add python.exe to PATH” seçeneğini
  işaretleyin. `py -3 --version` komutu çalışmalıdır.

**Port kullanımda**
: Sunucu 8877'den başlayarak boş port arar. Konsoldaki gerçek adresi kullanın.
  Gerekirse `python server.py --port 8890` ile sabit port seçin.

**İndirme 401/403 verdi**
: Scraper bilerek durur; mevcut doğrulanmış önbellek korunur. Erişim iznini
  aşmaya çalışmayın. Kaynak deposunun kullanım koşullarını kontrol edin.

**İlk Yarı sayfası boş**
: Hata değildir. Kaynakta bu sezon ilk yarı korner alanları tamamen `NULL`'dır.
  Proje bu alanı tahminle doldurmaz.

**Diziliş / sakatlık yok**
: Açık kaynak bu bilgiyi sağlamaz. Alan bilinçli olarak boştur.

**Test raporu nerede?**
: `data/test_report.json`; her testin durumu, süresi ve gerçek veri
  sayaçları yer alır.

**Veriyi sıfırdan yenilemek**
: `cache` klasörünü silip `baslat.bat` çalıştırın. Bu, kaynağa yeniden tam
  indirme yapar. Normal kullanımda buna gerek yoktur; koşullu istekler
  değişmeyen dosyaları atlar.

---

## Sınırlamalar

- Kaynak yalnızca açık CSV'lerdeki alanları sağlar; şut, topa sahip olma,
  hakem, diziliş, oyuncu ve sakatlık gibi alanlar bu derlemede yoktur.
- İlk yarı korner kırılımı bu sezon kaynakta yoktur.
- Korner verisi 14.144 maçın 2.623'ünde (%18,5) bulunur; geri kalan maçlar
  ortalamalara katılmaz.
- Düşük örneklemli liglerde ortalamalar dalgalanır; güven etiketi bunu
  gösterir.
- Walk-forward doğruluk oranı geçmiş performanstır, gelecek garantisi değildir.
- Proje bahis tavsiyesi vermez; yalnızca açık veriyi görselleştirir.

---

## Atıf

Veri: **open-matchday** (<https://github.com/oladeeayo/open-matchday>).
Bilgilendirme amaçlı, ticari olmayan kullanım. Sağlayıcı hakları
football-data.co.uk, ESPN, Soccerway, OpenLigaDB, fixturedownload ve FotMob'a
aittir. Opsiyonel ikinci kaynak: **openfootball/football.json**.
