"""Asistanla terminalden konuşmak için basit istemci (geliştirme ve deneme amaçlı)."""
from asistan import cevapla
from ortak import baglan

with baglan() as conn:
    print("Sözleşme asistanı hazır. Çıkmak için 'çıkış' yaz.\n")
    while True:
        soru = input("Sen: ").strip()
        if soru.lower() in ["çıkış", "cikis", "exit"]:
            break
        if not soru:
            continue
        cevap, kaynaklar = cevapla(conn, soru)
        print("\nAsistan:", cevap)
        for i, k in enumerate(kaynaklar, 1):
            print(f"  [{i}] {k['baslik']} | s. {k['sayfa']} | benzerlik: {k['benzerlik']:.3f}")
        print("-" * 60)
