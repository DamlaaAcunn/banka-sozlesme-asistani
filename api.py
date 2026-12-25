"""Asistanı HTTP üzerinden sunan FastAPI servisi.

Çalıştırma:  uvicorn api:app --reload --port 8001
Belgeler:    http://127.0.0.1:8001/docs
"""
import re

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from asistan import cevapla
from ortak import baglan

app = FastAPI(
    title="Kredi Kartı Sözleşmesi Asistanı",
    description="Sözleşme metnine dayanarak, kaynak göstererek cevap veren RAG asistanı.",
    version="1.0.0",
)


class SoruIstegi(BaseModel):
    soru: str = Field(min_length=3, max_length=500, examples=["Asgari ödeme tutarı ne kadar?"])


class Kaynak(BaseModel):
    baslik: str
    sayfa: str
    benzerlik: float


class CevapYaniti(BaseModel):
    cevap: str
    kaynaklar: list[Kaynak]


@app.get("/saglik")
def saglik():
    """Servis ve veritabanı ayakta mı?"""
    with baglan() as conn:
        conn.execute("SELECT 1")
    return {"durum": "ok"}


@app.post("/soru", response_model=CevapYaniti)
def soru_sor(istek: SoruIstegi):
    """Müşterinin sorusunu sözleşmeye göre cevaplar."""
    try:
        with baglan() as conn:
            cevap, kaynaklar = cevapla(conn, istek.soru)
    except RuntimeError:
        raise HTTPException(status_code=503, detail="Yapay zekâ servisi şu an yanıt vermiyor, lütfen tekrar deneyin.")

    # Sadece cevapta atıf yapılan kaynakları döndür: [1], [2] ...
    atif_yapilanlar = {int(n) for n in re.findall(r"\[(\d+)\]", cevap)}
    kaynaklar = [k for i, k in enumerate(kaynaklar, start=1) if i in atif_yapilanlar]

    return CevapYaniti(
        cevap=cevap,
        kaynaklar=[Kaynak(baslik=k["baslik"], sayfa=k["sayfa"], benzerlik=round(k["benzerlik"], 3)) for k in kaynaklar],
    )
