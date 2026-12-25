"""Ortak yardımcılar: ayarlar, embedding, veritabanı bağlantısı."""
import os
import time

import psycopg
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pgvector import Vector
from pgvector.psycopg import register_vector

load_dotenv()  # .env dosyasındaki ayarları ortam değişkenlerine yükler

client = genai.Client()  # GEMINI_API_KEY ortam değişkeninden okunur
EMBED_MODEL = os.environ.get("EMBED_MODEL", "gemini-embedding-001")
BOYUT = 768
DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://postgres:egitim123@localhost:5433/bankadb",
)


def tekrar_dene(islem, deneme_sayisi=4):
    """Sunucu meşgulse (5xx) üstel bekleme ile tekrar dener."""
    for deneme in range(deneme_sayisi):
        try:
            return islem()
        except errors.ServerError:
            bekle = 5 * 2 ** deneme
            print(f"   (sunucu meşgul, {bekle} sn bekleniyor)")
            time.sleep(bekle)
    raise RuntimeError("Servis şu an yanıt vermiyor")


def vektorlestir(metinler, gorev):
    """Metin listesini embedding vektörlerine çevirir."""
    sonuc = tekrar_dene(lambda: client.models.embed_content(
        model=EMBED_MODEL,
        contents=metinler,
        config=types.EmbedContentConfig(task_type=gorev, output_dimensionality=BOYUT),
    ))
    return [Vector(e.values) for e in sonuc.embeddings]


def baglan():
    """pgvector desteği etkin bir PostgreSQL bağlantısı döndürür."""
    conn = psycopg.connect(DATABASE_URL, autocommit=True)
    conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    register_vector(conn)
    return conn
