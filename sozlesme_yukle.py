"""Sözleşme PDF'ini okur, temizler, maddelere ve parçalara böler, vektörleştirip PostgreSQL'e yükler.

Kullanım:
    python sozlesme_yukle.py                                   # örnek sözleşmeyi yükler
    python sozlesme_yukle.py dosya.pdf                         # başka bir PDF'i yükler
    python sozlesme_yukle.py dosya.pdf --sadece-goster         # veritabanına yazmadan parçaları gösterir
"""
import re
import sys

from pypdf import PdfReader

VARSAYILAN_DOSYA = "ornek_dokumanlar/kredi_karti_sozlesmesi.pdf"
DOKUMAN_ADI = "Kredi Kartı Sözleşmesi"
MAKS_KARAKTER = 1500   # bundan uzun maddeler alt parçalara bölünür

# 1) Her sayfada tekrar eden ya da anlam taşımayan satırlar.
#    Yeni bir doküman türü eklerken genellikle sadece bu listeyi ve aşağıdaki kalıpları güncellemek yeterlidir.
GURULTU_KALIPLARI = [
    r"^\d+$",                                   # tek başına sayfa numarası
    r"^Sayfa \d+$",
    r"^Form No: .*$",
    r"^Sınıflandırma: .*$",
    r"^X Bankası A\.Ş\. \| .*$",                # örnek sözleşmenin üst bilgisi
    r"^X BANKASI BİREYSEL KREDİ KARTI SÖZLEŞMESİ$",
    r"^Eğitim amaçlı hayali örnektir\..*$",
    r"^ZBFRM-\d{4}-\d+$",                       # test edilen gerçek banka sözleşmesinin üst bilgileri
    r"^Türkiye Cumhuriyeti Ziraat Bankası Anonim Şirketi,",
    r"^Ticaret Sicil No:",
    r"^KREDİ KARTI (ve|VE) BANKA KARTI SÖZLEŞMESİ$",
    r"^MÜŞTERİ BİLGİLENDİRME$",
    r"^R e h n e",
]

# 2) Madde başlıkları: "MADDE 5 - KAYIP VEYA ÇALINTI KART" ya da "2. KARTIN MÜLKİYETİ, ..."
BASLIK_KALIBI = r"^(MADDE \d+ - .+|\d+\.\s+[A-ZÇĞİÖŞÜ][A-ZÇĞİÖŞÜ0-9 ,/()’'\-]+)$"

# 3) Numarası olmayan başlıklar
NUMARASIZ_BASLIKLAR = {"Kişisel Verilerin Korunması": "KİŞİSEL VERİLERİN KORUNMASI"}

# 4) İmza bölümü başlangıcı: okumayı burada bitir
BITIS_KALIBI = r"^T\.C\. ZİRAAT BANKASI A\.Ş\.$"

TABLO_SQL = """
CREATE TABLE IF NOT EXISTS dokuman_parcalari (
    id               BIGSERIAL PRIMARY KEY,
    dokuman          TEXT NOT NULL,
    baslik           TEXT NOT NULL,
    icerik           TEXT NOT NULL,
    embedding        VECTOR({boyut}) NOT NULL,
    sayfa_baslangic  INT,
    sayfa_bitis      INT,
    arama            TSVECTOR GENERATED ALWAYS AS (to_tsvector('turkish', icerik)) STORED,
    olusturma_zamani TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_dokuman_parcalari_embedding
    ON dokuman_parcalari USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_dokuman_parcalari_arama
    ON dokuman_parcalari USING gin (arama);
"""


def pdf_oku(dosya_yolu):
    """PDF'teki satırları (sayfa_no, satır) çiftleri olarak döndürür."""
    okuyucu = PdfReader(dosya_yolu)
    satirlar = []
    for sayfa_no, sayfa in enumerate(okuyucu.pages, start=1):
        for satir in (sayfa.extract_text() or "").split("\n"):
            satirlar.append((sayfa_no, satir.strip()))
    return satirlar


def gurultu_mu(satir):
    return any(re.match(k, satir) for k in GURULTU_KALIPLARI)


def maddelere_bol(satirlar):
    """Satırları maddelere böler. İlk başlıktan önceki metin 'GİRİŞ' olur."""
    maddeler = []
    aktif = {"baslik": "GİRİŞ", "satirlar": []}
    for sayfa_no, satir in satirlar:
        if re.match(BITIS_KALIBI, satir):
            break
        if not satir or gurultu_mu(satir):
            continue
        yeni_baslik = NUMARASIZ_BASLIKLAR.get(satir) or (satir if re.match(BASLIK_KALIBI, satir) else None)
        if yeni_baslik:
            maddeler.append(aktif)
            aktif = {"baslik": yeni_baslik, "satirlar": []}
        else:
            aktif["satirlar"].append((sayfa_no, satir))
    maddeler.append(aktif)
    return [m for m in maddeler if m["satirlar"]]


def parcalara_bol(madde):
    """Kısa maddeyi tek parça yapar; uzun maddeyi cümle/tanım sonlarından alt parçalara böler."""
    gruplar, grup, uzunluk = [], [], 0
    for sayfa_no, satir in madde["satirlar"]:
        grup.append((sayfa_no, satir))
        uzunluk += len(satir) + 1
        if uzunluk >= MAKS_KARAKTER and satir.endswith((".", ",")):
            gruplar.append(grup)
            grup, uzunluk = [], 0
    if grup:
        if gruplar and sum(len(s) for _, s in grup) < 500:   # çok kısa son parçayı bir öncekine ekle
            gruplar[-1].extend(grup)
        else:
            gruplar.append(grup)

    parcalar = []
    for i, g in enumerate(gruplar, start=1):
        baslik = madde["baslik"] if len(gruplar) == 1 else f"{madde['baslik']} (bölüm {i}/{len(gruplar)})"
        parcalar.append({
            "baslik": baslik,
            "metin": baslik + "\n" + " ".join(s for _, s in g),   # başlık her parçanın başında
            "sayfa_baslangic": g[0][0],
            "sayfa_bitis": g[-1][0],
        })
    return parcalar


def veritabanina_yukle(parcalar):
    from ortak import BOYUT, baglan, vektorlestir

    vektorler = vektorlestir([p["metin"] for p in parcalar], "RETRIEVAL_DOCUMENT")
    print(f"Vektörler hazır ({BOYUT} boyut).")

    with baglan() as conn:
        conn.execute(TABLO_SQL.format(boyut=BOYUT))
        with conn.transaction():
            conn.execute("DELETE FROM dokuman_parcalari")   # asistan tek doküman üzerinde çalışır
            for p, v in zip(parcalar, vektorler):
                conn.execute(
                    """INSERT INTO dokuman_parcalari
                       (dokuman, baslik, icerik, embedding, sayfa_baslangic, sayfa_bitis)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    (DOKUMAN_ADI, p["baslik"], p["metin"], v, p["sayfa_baslangic"], p["sayfa_bitis"]),
                )
        adet = conn.execute("SELECT count(*) FROM dokuman_parcalari").fetchone()[0]
    print(f"Yükleme tamam. Tablodaki toplam parça sayısı: {adet}")


if __name__ == "__main__":
    dosyalar = [a for a in sys.argv[1:] if not a.startswith("--")]
    dosya = dosyalar[0] if dosyalar else VARSAYILAN_DOSYA

    maddeler = maddelere_bol(pdf_oku(dosya))
    parcalar = [p for m in maddeler for p in parcalara_bol(m)]

    print(f"{len(maddeler)} madde, {len(parcalar)} parça:\n")
    for p in parcalar:
        sayfa = (f"s. {p['sayfa_baslangic']}" if p["sayfa_baslangic"] == p["sayfa_bitis"]
                 else f"s. {p['sayfa_baslangic']}-{p['sayfa_bitis']}")
        print(f"  {p['baslik'][:62]:<62} {sayfa:>9} | {len(p['metin']):>5} karakter")

    if "--sadece-goster" not in sys.argv:
        print()
        veritabanina_yukle(parcalar)
