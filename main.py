from fastapi import FastAPI, HTTPException, Body, Path, BackgroundTasks
from pydantic import BaseModel, Extra
from pymongo import MongoClient
from fastapi.responses import StreamingResponse
from contextlib import asynccontextmanager
import os
import uvicorn
import io
import re
import json
import datetime
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
from email.mime.application import MIMEApplication

# ==============================================================================
# --- SCELTA DEL DATABASE DI DESTINAZIONE ---
# ==============================================================================
DB_TARGET = os.getenv("DB_TARGET", "ATLAS").upper()

# ==============================================================================
# --- CONFIGURAZIONE MONGODB ---
# ==============================================================================
MONGO_URI_ATLAS = os.getenv(
    "MONGO_URI_ATLAS", 
    "mongodb+srv://marco:massimogaia@cluster0.pykspvk.mongodb.net/?retryWrites=true&w=majority"
)
MONGO_URI_LOCAL = os.getenv(
    "MONGO_URI_LOCAL", 
    "mongodb://marco:massimogaia@localhost:27017/"
)

client = None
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
    print(f"⚠️ ATTENZIONE: DB_TARGET='{DB_TARGET}' non valido. Usa 'ATLAS' o 'LOCAL'.")

# ==============================================================================
# --- LISTA DELLE COUNTRY AMMESSE ---
# ==============================================================================
allowed_collections = [
    "eInvoiceBelgium", "eInvoiceMalaysia", 
    "eInvoiceSaudiArabia", "eInvoiceTurkey", "eInvoiceGermany", 
    "eInvoiceGreek", "eInvoicePoland", "eInvoiceRomanian", "eInvoiceFrance"
]
allowed_countries = [c.replace("eInvoice", "") for c in allowed_collections if c.startswith("eInvoice")]

# ==============================================================================
# --- FUNZIONI DI SUPPORTO ---
# ==============================================================================
def find_key_in_dict(d: dict, target_key: str):
    if target_key in d:
        return d[target_key]
    for k, v in d.items():
        if isinstance(v, dict):
            result = find_key_in_dict(v, target_key)
            if result is not None:
                return result
    return None

def flatten_dict(d: dict, parent_key: str = '', sep: str = '.') -> dict:
    items = []
    for k, v in d.items():
        new_key = f"{parent_key}{sep}{k}" if parent_key else k
        if isinstance(v, dict):
            items.extend(flatten_dict(v, new_key, sep=sep).items())
        else:
            final_key = new_key.split(sep)[-1]
            items.append((final_key, v))
    return dict(items)

# ==============================================================================
# --- MODELLI PYDANTIC ---
# ==============================================================================
class InvoicePayload(BaseModel):
    requestId: str
    status: str
    class Config:
        extra = Extra.allow

class EmailConfig(BaseModel):
    user: str
    email: str
    to: list[str]
    subject: str
    body: str
    country: list[str]

# ==============================================================================
# --- LIFESPAN EVENT ---
# ==============================================================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    if db is not None:
        try:
            if "email_configs" not in db.list_collection_names():
                print("⚠️ Collezione 'email_configs' non trovata. Creazione in corso...")
                collection = db["email_configs"]
                default_config = {
                    "user": "Marco",
                    "email": "gianmarco.sigismondi@gmail.com",
                    "to": ["gianmarco.sigismondi@gmail.com"],
                    "subject": "Report Anomalie",
                    "body": "In allegato i grafici (mensile e giornaliero) e i JSON di oggi.",
                    "country": allowed_countries
                }
                collection.insert_one(default_config)
                print("✅ Collezione 'email_configs' creata e popolata.")
            else:
                print("✅ Collezione 'email_configs' già esistente.")
        except Exception as e:
            print(f"❌ Errore durante l'inizializzazione di email_configs: {e}")
            
    yield
    print("🛑 Server in spegnimento...")

app = FastAPI(lifespan=lifespan)

# ==============================================================================
# --- ENDPOINT DI INSERIMENTO ---
# ==============================================================================
@app.post("/inserisci/{country}")
async def inserisci_fattura(
    country: str = Path(..., description="Il paese di provenienza"),
    payload: dict = Body(...)
):
    if db is None:
        raise HTTPException(status_code=500, detail="Database non configurato.")

    if country not in allowed_countries:
        raise HTTPException(status_code=400, detail=f"Country errata. Valori ammessi: {', '.join(allowed_countries)}")

    request_id = payload.get("requestId")
    if not request_id:
        raise HTTPException(status_code=400, detail="requestId errato o assente.")
    
    if not re.match(r"^\d{3}-\d{3}-\d{3}-\d{3}-\d{13}-\d{5}$", str(request_id)):
        raise HTTPException(status_code=400, detail="Formato requestId non valido.")

    payable_val = find_key_in_dict(payload, "payableReceivable")
    if payable_val is None:
        raise HTTPException(status_code=400, detail="status assente (payableReceivable non trovato).")

    try:
        documento_flat = flatten_dict(payload)
        documento_flat["country"] = country

        now = datetime.datetime.now(datetime.timezone.utc).astimezone()
        timestamp_str = now.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + now.strftime("%z")
        timestamp_str = timestamp_str[:-2] + ":" + timestamp_str[-2:]
        documento_flat["timestamp"] = timestamp_str
        
        collection = db["anomalie"]
        result = collection.insert_one(documento_flat)
        print(f"✅ Documento inserito in 'anomalie'. ID: {result.inserted_id}")

        return {
            "status": "success",
            "message": f"Documento {request_id} elaborato",
            "inserted_id": str(result.inserted_id)
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Errore generico: {str(e)}")

# ==============================================================================
# --- ENDPOINT DI LETTURA E GRAFICI (invariati) ---
# ==============================================================================
@app.get("/leggi/{country}")
async def leggi_fatture(country: str = Path(...)):
    if db is None: raise HTTPException(status_code=500, detail="DB non configurato.")
    if country not in allowed_countries: raise HTTPException(status_code=400, detail="Country errata.")
    try:
        documenti = list(db["anomalie"].find({"country": country}).limit(100))
        for doc in documenti: doc["_id"] = str(doc["_id"])
        return {"status": "success", "count": len(documenti), "data": documenti}
    except Exception as e: raise HTTPException(status_code=500, detail=str(e))

@app.get("/countries")
async def get_countries():
    if db is None: raise HTTPException(status_code=500, detail="DB non configurato.")
    try:
        countries = [c for c in db["anomalie"].distinct("country") if c]
        return {"status": "success", "total": len(countries), "countries": countries}
    except Exception as e: raise HTTPException(status_code=500, detail=str(e))

@app.get("/countries/count")
async def get_countries_count():
    if db is None: raise HTTPException(status_code=500, detail="DB non configurato.")
    try:
        pipeline = [{"$group": {"_id": "$country", "count": {"$sum": 1}}}, {"$sort": {"count": -1}}]
        risultati = list(db["anomalie"].aggregate(pipeline))
        counts = {r["_id"]: r["count"] for r in risultati if r["_id"]}
        return {"status": "success", "total_documents": sum(counts.values()), "counts_by_country": counts}
    except Exception as e: raise HTTPException(status_code=500, detail=str(e))

@app.get("/grafico")
async def get_grafico():
    if db is None: raise HTTPException(status_code=500, detail="DB non configurato.")
    try:
        pipeline = [{"$group": {"_id": {"country": "$country", "status": "$status"}, "count": {"$sum": 1}}}, {"$sort": {"count": -1}}]
        risultati = list(db["anomalie"].aggregate(pipeline))
        if not risultati: raise HTTPException(status_code=404, detail="Nessun dato.")
        labels = [f"{r['_id']['country']} - {r['_id']['status']}" for r in risultati if r['_id']['country'] and r['_id']['status']]
        sizes = [r["count"] for r in risultati if r['_id']['country'] and r['_id']['status']]
        plt.figure(figsize=(10, 6))
        if len(labels) <= 10:
            plt.pie(sizes, labels=labels, autopct='%1.1f%%', startangle=140, colors=plt.cm.Paired.colors)
        else:
            plt.barh(labels, sizes, color=plt.cm.Paired.colors)
            plt.gca().invert_yaxis()
        plt.title(f"Distribuzione (Target: {DB_TARGET})")
        buf = io.BytesIO()
        plt.savefig(buf, format='png', bbox_inches='tight', dpi=100)
        buf.seek(0)
        plt.close()
        return StreamingResponse(buf, media_type="image/png")
    except Exception as e: raise HTTPException(status_code=500, detail=str(e))

# ==============================================================================
# --- CONFIGURAZIONE EMAIL ---
# ==============================================================================
@app.post("/email-config")
async def create_email_config(config: EmailConfig):
    if db is None: raise HTTPException(status_code=500, detail="DB non configurato.")
    try:
        result = db["email_configs"].insert_one(config.model_dump())
        return {"status": "success", "inserted_id": str(result.inserted_id)}
    except Exception as e: raise HTTPException(status_code=500, detail=str(e))

# ==============================================================================
# --- INVIO EMAIL CON GRAFICI E ALLEGATI ---
# ==============================================================================
def invia_email_report(config: dict, country: str, grafico_mensile: bytes, grafico_giornaliero: bytes, json_bytes: bytes, mese: str, giorno: str):
    SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER = os.getenv("SMTP_USER", "gianmarco.sigismondi@gmail.com")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "dswa wdxv oqkl doyx")
    
    if not SMTP_USER or not SMTP_PASSWORD:
        print(f"⚠️ SMTP non configurato. Simulo invio email per {country} a {config['to']}")
        return

    msg = MIMEMultipart("mixed") # 'mixed' permette di avere allegati veri
    msg["Subject"] = f"{config['subject']} - {country} ({mese})"
    msg["From"] = SMTP_USER
    msg["To"] = ", ".join(config["to"])
    
    # Corpo HTML con le due immagini inline
    html_body = f"""
    <html>
    <body>
        <p>{config['body']}</p>
        <p><strong>Country:</strong> {country}</p>
        <p><strong>Periodo Mensile:</strong> {mese}</p>
        <p><strong>Periodo Giornaliero:</strong> {giorno}</p>
        
        <h3>Grafico Mensile</h3>
        <img src="cid:grafico_mensile_{country}" alt="Grafico Mensile {country}" style="max-width: 100%;">
        
        <h3>Grafico Giornaliero</h3>
        <img src="cid:grafico_giornaliero_{country}" alt="Grafico Giornaliero {country}" style="max-width: 100%;">
        
        <p>In allegato trovi il file JSON con i dettagli di oggi.</p>
    </body>
    </html>
    """
    
    # Creiamo una parte "related" per le immagini inline
    msg_related = MIMEMultipart("related")
    msg_related.attach(MIMEText(html_body, "html", "utf-8"))
    
    # Allega immagine mensile
    img_mese = MIMEImage(grafico_mensile)
    img_mese.add_header('Content-ID', f'<grafico_mensile_{country}>')
    img_mese.add_header('Content-Disposition', 'inline', filename=f'grafico_mensile_{country}.png')
    msg_related.attach(img_mese)
    
    # Allega immagine giornaliera
    img_giorno = MIMEImage(grafico_giornaliero)
    img_giorno.add_header('Content-ID', f'<grafico_giornaliero_{country}>')
    img_giorno.add_header('Content-Disposition', 'inline', filename=f'grafico_giornaliero_{country}.png')
    msg_related.attach(img_giorno)
    
    # Aggiungi la parte related al messaggio principale
    msg.attach(msg_related)
    
    # Allega il file JSON come vero allegato
    json_part = MIMEApplication(json_bytes, _subtype="json")
    json_part.add_header('Content-Disposition', 'attachment', filename=f'anomalie_{country}_{giorno}.json')
    msg.attach(json_part)
    
    try:
        context = ssl.create_default_context()
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.starttls(context=context)
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.send_message(msg)
        print(f"✅ Email inviata per {country} a {config['to']}")
    except Exception as e:
        print(f"❌ Errore invio email per {country}: {e}")

@app.post("/invia-grafici")
async def invia_grafici(background_tasks: BackgroundTasks):
    if db is None:
        raise HTTPException(status_code=500, detail="Database non configurato.")
    try:
        configs = list(db["email_configs"].find())
        if not configs:
            raise HTTPException(status_code=404, detail="Nessuna configurazione email trovata.")
        
        adesso = datetime.datetime.now()
        mese_corrente = adesso.strftime("%B %Y")
        giorno_corrente = adesso.strftime("%Y-%m-%d")
        anno = adesso.year
        mese = adesso.month
        
        for config in configs:
            for country in config.get("country", []):
                # --- 1. Dati Mensili ---
                regex_mese = f"^{anno}-{mese:02d}"
                pipeline_mese = [
                    {"$match": {"country": country, "timestamp": {"$regex": regex_mese}}},
                    {"$group": {"_id": "$status", "count": {"$sum": 1}}}
                ]
                risultati_mese = list(db["anomalie"].aggregate(pipeline_mese))
                
                # --- 2. Dati Giornalieri (e JSON) ---
                regex_giorno = f"^{giorno_corrente}"
                pipeline_giorno = [
                    {"$match": {"country": country, "timestamp": {"$regex": regex_giorno}}},
                    {"$group": {"_id": "$status", "count": {"$sum": 1}}}
                ]
                risultati_giorno = list(db["anomalie"].aggregate(pipeline_giorno))
                
                # Estraiamo i documenti JSON completi di oggi
                documenti_giorno = list(db["anomalie"].find({"country": country, "timestamp": {"$regex": regex_giorno}}))
                for doc in documenti_giorno:
                    doc["_id"] = str(doc["_id"]) # Serializzabile
                
                if not risultati_mese and not risultati_giorno:
                    print(f"⚠️ Nessun dato per {country} nel mese o nel giorno. Salto.")
                    continue
                
                # Genera Grafico Mensile (se ci sono dati)
                grafico_mensile_bytes = b""
                if risultati_mese:
                    labels_m = [r["_id"] for r in risultati_mese]
                    sizes_m = [r["count"] for r in risultati_mese]
                    plt.figure(figsize=(8, 6))
                    plt.pie(sizes_m, labels=labels_m, autopct='%1.1f%%', startangle=140, colors=plt.cm.Paired.colors)
                    plt.title(f"Mensile - {country} ({mese_corrente})")
                    plt.axis('equal')
                    buf = io.BytesIO()
                    plt.savefig(buf, format='png', bbox_inches='tight', dpi=100)
                    grafico_mensile_bytes = buf.getvalue()
                    plt.close()
                
                # Genera Grafico Giornaliero (se ci sono dati)
                grafico_giornaliero_bytes = b""
                if risultati_giorno:
                    labels_g = [r["_id"] for r in risultati_giorno]
                    sizes_g = [r["count"] for r in risultati_giorno]
                    plt.figure(figsize=(8, 6))
                    plt.pie(sizes_g, labels=labels_g, autopct='%1.1f%%', startangle=140, colors=plt.cm.Paired.colors)
                    plt.title(f"Giornaliero - {country} ({giorno_corrente})")
                    plt.axis('equal')
                    buf = io.BytesIO()
                    plt.savefig(buf, format='png', bbox_inches='tight', dpi=100)
                    grafico_giornaliero_bytes = buf.getvalue()
                    plt.close()
                
                # Prepara il JSON in bytes per l'allegato
                json_bytes = json.dumps(documenti_giorno, indent=4, ensure_ascii=False).encode('utf-8')
                
                # Invia in background
                background_tasks.add_task(
                    invia_email_report, 
                    config, country, grafico_mensile_bytes, grafico_giornaliero_bytes, json_bytes, mese_corrente, giorno_corrente
                )
        
        return {
            "status": "success",
            "message": f"Invio report (mensile, giornaliero, JSON) per {mese_corrente} avviato in background."
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Errore: {str(e)}")

# ==============================================================================
# --- CONFIGURAZIONE AVVIO ---
# ==============================================================================
if __name__ == "__main__":
    port = int(os.getenv("PORT", 8080))
    host = "0.0.0.0" if "RENDER" in os.environ else "127.0.0.1"
    print(f"🚀 Avvio del server su http://{host}:{port}")
    uvicorn.run(app, host=host, port=port)