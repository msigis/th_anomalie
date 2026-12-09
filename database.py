import os
from pymongo import MongoClient

DB_TARGET = os.getenv("DB_TARGET", "ATLAS").upper()
MONGO_URI_ATLAS = os.getenv("MONGO_URI_ATLAS", "mongodb+srv://marco:massimogaia@cluster0.pykspvk.mongodb.net/?retryWrites=true&w=majority")
MONGO_URI_LOCAL = os.getenv("MONGO_URI_LOCAL", "mongodb://marco:massimogaia@localhost:27017/")

db = None

if DB_TARGET == "ATLAS":
    try:
        client = MongoClient(MONGO_URI_ATLAS)
        db = client["trusthub"]
        print("✅ Connessione a MongoDB ATLAS inizializzata (DB: trusthub).")
    except Exception as e:
        print(f"❌ Errore di connessione ad Atlas: {e}")
elif DB_TARGET == "LOCAL":
    try:
        client = MongoClient(MONGO_URI_LOCAL)
        db = client["trusthub"]
        print("✅ Connessione a MongoDB LOCALE inizializzata (DB: trusthub).")
    except Exception as e:
        print(f"❌ Errore di connessione a MongoDB Locale: {e}")
else:
    print(f"⚠️ ATTENZIONE: DB_TARGET='{DB_TARGET}' non valido.")