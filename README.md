# Banka Sözleşme Asistanı (RAG)

Kredi kartı sözleşmesi hakkındaki müşteri sorularını **sözleşme metnine dayanarak**, **kaynak ve sayfa numarası göstererek** cevaplayan bir yapay zekâ asistanı.

Asistan cevap uydurmaz: Sözleşmede bilgi yoksa bunu söyler, şartları ve istisnaları atlamaz, kesin rakam bulunmayan sorularda müşteriyi doğru yere yönlendirir.

## Örnek

**İstek**
```http
POST /soru
{"soru": "Kartım çalınırsa en fazla ne kadar sorumlu olurum?"}
```

**Yanıt** (depodaki örnek sözleşmeyle; cevap metni ve skorlar her çalıştırmada biraz değişebilir)
```json
{
  "cevap": "Kartınızın çalınması durumunda, bildirimden önceki 24 saat içinde gerçekleşen yetkisiz işlemlerden sınırlı tutarda sorumlusunuz; bildirimden sonraki işlemlerden sorumlu tutulmazsınız [1]. Ancak ağır ihmaliniz veya kastınız varsa bu sınır uygulanmaz [1].",
  "kaynaklar": [
    {"baslik": "MADDE 5 - KAYIP VEYA ÇALINTI KART", "sayfa": "1", "benzerlik": 0.76}
  ]
}
```

## Mimari

```mermaid
flowchart LR
    subgraph Yükleme["Yükleme (sozlesme_yukle.py)"]
        PDF[Sözleşme PDF] --> T[Metin çıkarma ve temizleme]
        T --> P[Madde bazlı parçalama]
        P --> E1[Embedding]
    end
    E1 --> DB[(PostgreSQL + pgvector)]
    subgraph Soru["Soru-cevap (api.py)"]
        S[Soru] --> E2[Embedding]
        E2 --> H[Hibrit arama: vektör + full-text, RRF]
        H --> K[Eşik kontrolü]
        K --> L[LLM: kaynaklı cevap]
    end
    DB --> H
```

## Özellikler ve tasarım kararları

| Konu | Yaklaşım | Neden |
|---|---|---|
| PDF işleme | Üst/alt bilgi satırları regex ile temizlenir, sayfa sınırından bağımsız olarak madde başlıklarına göre bölünür | Sayfa ortasından bölünen maddeler tek parça kalır |
| Parçalama | Kısa maddeler tek parça; 1500 karakteri aşan maddeler cümle sonlarından alt parçalara bölünür, her parçanın başına madde başlığı eklenir | Şart ve istisnaların ayrı parçalara düşmesini azaltır, parça tek başına okunduğunda da konusu bellidir |
| Vektör deposu | PostgreSQL + pgvector, 768 boyutlu vektörler, HNSW indeksi | Ayrı bir veritabanı ürünü gerekmez; vektörler iş verisinin yanında durur |
| Arama | Anlamsal arama (kosinüs) + PostgreSQL Türkçe full-text arama, Reciprocal Rank Fusion ile birleştirilir | "muaccel", "6698" gibi nadir terimleri kelime araması, doğal dildeki soruları anlamsal arama yakalar |
| Alakasız sorular | Bir parça, anlamsal benzerliği eşiği geçerse ya da kelime aramasında birinci sıradaysa modele verilir; hiçbiri geçmezse model çağrılmaz | Halüsinasyonu ve gereksiz maliyeti önler |
| Prompt | Sadece kaynaklara dayanma, her bilgiye kaynak numarası, şart/istisnaları belirtme, rakam uydurmama, sade dil, "siz" hitabı, kısmi bilgi için few-shot örnek, prompt injection'a karşı kural | Bankacılıkta yanlış veya eksik bilgi müşteri şikâyetine ve hukuki riske dönüşebilir |
| Dayanıklılık | 5xx hatalarında üstel bekleme ile yeniden deneme; servis yanıt vermezse API 503 döner | Dış servis kesintileri kullanıcıya anlamlı bir hata olarak yansır |
| API | FastAPI, Pydantic ile istek doğrulama (3–500 karakter), sadece cevapta atıf yapılan kaynaklar döndürülür | Geçersiz istekler modele ulaşmadan reddedilir |

## Değerlendirme

Asistan, 20 soruluk bir test setiyle ölçülür (17 sözleşmeden cevaplanabilir soru, 3 kapsam dışı soru). Cevaplar iki yöntemle puanlanır: beklenen ifadeleri arayan kelime kontrolü ve cevabı anlamına göre değerlendiren ikinci bir model (LLM-as-judge).

| Ölçüm | Sonuç |
|---|---|
| Getirme isabeti (doğru madde kaynaklar arasında) | 100% (17/17) |
| İlk sıra isabeti | 94% (16/17) |
| Doğru cevap (hakem) | 100% (17/17) |
| Uydurma (hakem) | 0 |
| Kapsam dışı sorularda doğru reddetme | 100% (3/3) |

Eşik değeri (0.65) farklı değerler denenerek seçildi: 0.60–0.70 aralığında sonuçlar aynı kalırken 0.75'te getirme isabeti %82'ye düşüyor. Değerlendirme, kapsam dışı bir sorunun ("konut kredisi") anlamsal benzerlik ve kelime araması kapılarından geçtiğini, son katmanda modelin doğru şekilde reddettiğini gösterdi; bu durum tek bir eşikle çözülemediği için ölçüldü ve belgelendi.

Test seti küçüktür ve sorular sözleşme bilinerek hazırlanmıştır; sonuçlar gerçek kullanıcı sorularındaki başarıyı doğrudan temsil etmez.

python degerlendir.py --sadece-arama      # sadece arama (hızlı)
python degerlendir.py --hakem             # arama + cevap + hakem
python degerlendir.py --sadece-arama --esik 0.70

## Teknolojiler

Python · FastAPI · PostgreSQL 17 · pgvector · Google Gemini (LLM ve embedding) · pypdf · Docker

## Kurulum

**Gereksinimler:** Python 3.11+, Docker, bir [Google AI Studio](https://aistudio.google.com) API anahtarı.

```bash
# 1) Veritabanını başlat
docker compose up -d

# 2) Sanal ortam ve bağımlılıklar
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS / Linux
pip install -r requirements.txt

# 3) Ayarlar
copy .env.example .env         # Windows  (macOS / Linux: cp .env.example .env)
# .env dosyasını açıp GEMINI_API_KEY değerini yazın

# 4) Örnek sözleşmeyi yükle
python sozlesme_yukle.py

# 5) API'yi başlat
uvicorn api:app --reload --port 8001
```

Swagger arayüzü: <http://127.0.0.1:8001/docs>

Terminalden denemek için: `python terminal.py`

## Kendi dokümanınızla kullanmak

```bash
python sozlesme_yukle.py yol/sozlesme.pdf --sadece-goster   # önce parçaları kontrol edin
python sozlesme_yukle.py yol/sozlesme.pdf                   # sonra yükleyin
```

Farklı bir doküman formatı için `sozlesme_yukle.py` dosyasının başındaki `GURULTU_KALIPLARI` ve `BASLIK_KALIBI` ayarlarını güncellemek genellikle yeterlidir.

Proje, depodaki hayali örnek sözleşmenin yanı sıra bir bankanın web sitesinde herkese açık yayınlanan 17 sayfalık bir kredi kartı sözleşmesiyle de test edilmiştir (37 parça). Gerçek banka dokümanları depoya eklenmemiştir.

## Proje yapısı

```
├── api.py                  # FastAPI servisi
├── asistan.py              # Arama + prompt + cevap üretme
├── ortak.py                # Ayarlar, embedding, veritabanı bağlantısı
├── sozlesme_yukle.py       # PDF okuma, temizleme, parçalama, yükleme
├── terminal.py             # Terminal istemcisi
├── docker-compose.yml      # PostgreSQL + pgvector
├── requirements.txt
├── .env.example
└── ornek_dokumanlar/
    └── kredi_karti_sozlesmesi.pdf   # hayali örnek sözleşme
```

## Sınırlamalar ve sonraki adımlar

- [ ] Soru-cevap çiftlerinden oluşan bir test seti ile ölçüm (retrieval isabeti, cevap doğruluğu) ve eşik/ağırlık kalibrasyonu
- [ ] Birden fazla doküman ve doküman türüne göre filtreleme
- [ ] Konuşma geçmişi (çok turlu sohbet)
- [ ] Kişisel veri maskeleme (TCKN, IBAN, kart numarası)
- [ ] Bağlantı havuzu, loglama, maliyet takibi ve servisin Docker imajı olarak paketlenmesi

> Bu proje eğitim amaçlıdır. Örnek sözleşme hayalidir ve gerçek bir bankaya ait değildir.
