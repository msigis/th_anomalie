from fastapi import FastAPI, HTTPException, Body, Path
from pydantic import BaseModel, Extra
from pymongo import MongoClient
from fastapi.responses import StreamingResponse
import os
import uvicorn
import io
import re
import matplotlib
matplotlib.use('Agg')  # Backend non interattivo obbligatorio per Render
import matplotlib.pyplot as plt

app = FastAPI()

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

# --- Inizializzazione Client in base alla scelta ---
client = None
db = None
collection = None

if DB_TARGET == "ATLAS":
    try:
        client = MongoClient(MONGO_URI_ATLAS)
        db = client["json_data_db"]
        # La collezione verrà scelta dinamicamente in base al country
        print("✅ Connessione a MongoDB ATLAS inizializzata (Target: ATLAS).")
    except Exception as e:
        print(f"❌ Errore di connessione ad Atlas: {e}")
        
elif DB_TARGET == "LOCAL":
    try:
        client = MongoClient(MONGO_URI_LOCAL)
        db = client["json_data_db"]
        print("✅ Connessione a MongoDB LOCALE inizializzata (Target: LOCAL).")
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
# Estrae solo i nomi dei paesi (es. "Belgium", "Romanian")
allowed_countries = [c.replace("eInvoice", "") for c in allowed_collections if c.startswith("eInvoice")]

# ==============================================================================
# --- FUNZIONI DI SUPPORTO ---
# ==============================================================================
def find_key_in_dict(d: dict, target_key: str):
    """Cerca una chiave in un dizionario annidato e restituisce il valore."""
    if target_key in d:
        return d[target_key]
    for k, v in d.items():
        if isinstance(v, dict):
            result = find_key_in_dict(v, target_key)
            if result is not None:
                return result
    return None

def flatten_dict(d: dict, parent_key: str = '', sep: str = '.') -> dict:
    """Appiattisce un dizionario annidato in un unico livello."""
    items = []
    for k, v in d.items():
        new_key = f"{parent_key}{sep}{k}" if parent_key else k
        if isinstance(v, dict):
            items.extend(flatten_dict(v, new_key, sep=sep).items())
        else:
            items.append((new_key, v))
    return dict(items)

# ==============================================================================
# --- MODELLO PYDANTIC ---
# ==============================================================================
class InvoicePayload(BaseModel):
    requestId: str
    status: str
    class Config:
        extra = Extra.allow

# ==============================================================================
# --- ENDPOINT DI INSERIMENTO ---
# ==============================================================================
@app.post("/inserisci/{country}")
async def inserisci_fattura(
    country: str = Path(..., description="Il paese di provenienza (es. Belgium, Romanian)"),
    payload: dict = Body(...)
):
    if db is None:
        raise HTTPException(status_code=500, detail="Database non configurato o non raggiungibile.")

    # 1. Validazione del Country
    if country not in allowed_countries:
        raise HTTPException(
            status_code=400, 
            detail=f"Country errata. Valori ammessi: {', '.join(allowed_countries)}"
        )

    # 2. Validazione requestId alla radice
    request_id = payload.get("requestId")
    if not request_id:
        raise HTTPException(status_code=400, detail="requestId errato o assente.")
    
    # Controllo opzionale sul formato (es. "022-001-001-001-1796326789964-36007")
    if not re.match(r"^\d{3}-\d{3}-\d{3}-\d{3}-\d{13}-\d{5}$", str(request_id)):
        raise HTTPException(status_code=400, detail="Formato requestId non valido (atteso: XXX-XXX-XXX-XXX-XXXXXXXXXXXXX-XXXXX).")

    # 3. Validazione payableReceivable (cerca ovunque nel JSON)
    payable_val = find_key_in_dict(payload, "payableReceivable")
    if payable_val is None:
        raise HTTPException(status_code=400, detail="status assente (payableReceivable non trovato nel JSON).")

    try:
        # 4. Appiattimento del JSON
        documento_flat = flatten_dict(payload)
        
        # Aggiunge il country come campo principale
        documento_flat["country"] = country
        
        # 5. Selezione dinamica della collezione
        collection_name = f"eInvoice{country}"
        collection = db[collection_name]
        
        # Inserimento
        result = collection.insert_one(documento_flat)
        print(f"✅ Documento inserito in {collection_name}. ID: {result.inserted_id}")

        return {
            "status": "success",
            "message": f"Documento {request_id} elaborato",
            "target": DB_TARGET,
            "collection": collection_name,
            "inserted_id": str(result.inserted_id)
        }

    except Exception as e:
        print(f"❌ Errore inserimento: {e}")
        raise HTTPException(status_code=500, detail=f"Errore generico: {str(e)}")

# ==============================================================================
# --- ENDPOINT DI LETTURA (GET) ---
# ==============================================================================
@app.get("/leggi/{country}")
async def leggi_fatture(country: str = Path(..., description="Filtra per paese (es. Belgium)")):
    if db is None:
        raise HTTPException(status_code=500, detail="Database non configurato.")

    if country not in allowed_countries:
        raise HTTPException(status_code=400, detail=f"Country errata. Valori ammessi: {', '.join(allowed_countries)}")

    try:
        collection_name = f"eInvoice{country}"
        collection = db[collection_name]
        
        documenti = list(collection.find().limit(100)) # Limitiamo a 100 per non sovraccaricare
        
        for doc in documenti:
            doc["_id"] = str(doc["_id"])
            
        return {
            "status": "success",
            "target": DB_TARGET,
            "collection": collection_name,
            "count": len(documenti),
            "data": documenti
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Errore durante la lettura: {str(e)}")

# ==============================================================================
# --- ENDPOINT GET: LISTA DELLE COUNTRY UNICHE ---
# ==============================================================================
@app.get("/countries")
async def get_countries():
    if db is None:
        raise HTTPException(status_code=500, detail="Database non configurato.")

    try:
        # Recupera tutte le collezioni dal database
        collections_list = db.list_collection_names()
        
        # Filtra solo quelle che iniziano con 'eInvoice'
        invoice_collections = [c for c in collections_list if c.startswith("eInvoice")]
        
        # Estrae i nomi dei paesi
        countries = [c.replace("eInvoice", "") for c in invoice_collections]
        
        return {
            "status": "success",
            "target": DB_TARGET,
            "total": len(countries),
            "countries": countries
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Errore durante l'estrazione: {str(e)}")

# ==============================================================================
# --- ENDPOINT GET: GRAFICO A TORTA O BARRE (COUNTRY + STATUS) ---
# ==============================================================================
@app.get("/grafico")
async def get_grafico():
    if db is None:
        raise HTTPException(status_code=500, detail="Database non configurato.")

    try:
        # Aggrega i dati da tutte le collezioni eInvoice*
        pipeline = [
            {"$group": {"_id": {"country": "$country", "status": "$status"}, "count": {"$sum": 1}}},
            {"$sort": {"count": -1}}
        ]
        
        # Esegue l'aggregazione su tutte le collezioni (usando $unionWith se necessario, ma qui semplifichiamo)
        # Per semplicità, iteriamo su tutte le collezioni eInvoice* e sommiamo i risultati
        collections_list = db.list_collection_names()
        invoice_collections = [c for c in collections_list if c.startswith("eInvoice")]
        
        risultati = []
        for coll_name in invoice_collections:
            coll = db[coll_name]
            risultati.extend(list(coll.aggregate(pipeline)))

        if not risultati:
            raise HTTPException(status_code=404, detail="Nessun dato trovato per generare il grafico.")

        # Raggruppa i risultati combinati (se lo stesso paese/status appare in più collezioni)
        combined_counts = {}
        for r in risultati:
            key = (r['_id']['country'], r['_id']['status'])
            combined_counts[key] = combined_counts.get(key, 0) + r['count']
            
        labels = [f"{k[0]} - {k[1]}" for k in combined_counts.keys()]
        sizes = list(combined_counts.values())

        # Crea il grafico
        plt.figure(figsize=(10, 6))
        if len(labels) <= 10:
            plt.pie(sizes, labels=labels, autopct='%1.1f%%', startangle=140, colors=plt.cm.Paired.colors)
            plt.title(f"Distribuzione per Country e Status (Target: {DB_TARGET})")
            plt.axis('equal')
        else:
            plt.barh(labels, sizes, color=plt.cm.Paired.colors)
            plt.xlabel("Numero di documenti")
            plt.title(f"Distribuzione per Country e Status (Target: {DB_TARGET})")
            plt.gca().invert_yaxis()

        plt.tight_layout()

        buf = io.BytesIO()
        plt.savefig(buf, format='png', bbox_inches='tight', dpi=100)
        buf.seek(0)
        plt.close()

        return StreamingResponse(buf, media_type="image/png")

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Errore durante la generazione del grafico: {str(e)}")

# ==============================================================================
# --- CONFIGURAZIONE AVVIO ---
# ==============================================================================
if __name__ == "__main__":
    port = int(os.getenv("PORT", 8080))
    host = "0.0.0.0" if "RENDER" in os.environ else "127.0.0.1"
    
    print(f"🚀 Avvio del server su http://{host}:{port}")
    uvicorn.run(app, host=host, port=port)