from fastapi import FastAPI, HTTPException, Body, Path
from pydantic import BaseModel, Extra
from pymongo import MongoClient
from fastapi.responses import StreamingResponse
import os
import uvicorn
import io
import matplotlib.pyplot as plt


app = FastAPI()

# ==============================================================================
# --- SCELTA DEL DATABASE DI DESTINAZIONE ---
# ==============================================================================
# Imposta questa variabile per scegliere dove scrivere:
#   "ATLAS"  -> scrive solo su MongoDB Atlas (Cloud)
#   "LOCAL"  -> scrive solo sul MongoDB Locale (Docker)
# Puoi anche sovrascriverla tramite variabile d'ambiente su Render.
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
collection = None

if DB_TARGET == "ATLAS":
    try:
        client = MongoClient(MONGO_URI_ATLAS)
        db = client["json_data_db"]
        collection = db["documenti_generici"]
        print("✅ Connessione a MongoDB ATLAS inizializzata (Target: ATLAS).")
    except Exception as e:
        print(f"❌ Errore di connessione ad Atlas: {e}")
        
elif DB_TARGET == "LOCAL":
    try:
        client = MongoClient(MONGO_URI_LOCAL)
        db = client["json_data_db"]
        collection = db["documenti_generici"]
        print("✅ Connessione a MongoDB LOCALE inizializzata (Target: LOCAL).")
    except Exception as e:
        print(f"❌ Errore di connessione a MongoDB Locale: {e}")
        
else:
    print(f"⚠️ ATTENZIONE: DB_TARGET='{DB_TARGET}' non valido. Usa 'ATLAS' o 'LOCAL'.")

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
    country: str = Path(..., description="Il paese di provenienza (es. IT, BE, US)"),
    payload: InvoicePayload = Body(...)
):
    if collection is None:
        raise HTTPException(status_code=500, detail="Database non configurato o non raggiungibile.")

    try:
        # Prepara il documento
        documento = payload.model_dump()
        documento["country"] = country
        
        # Inserimento sul database scelto
        result = collection.insert_one(documento)
        print(f"✅ Documento inserito su {DB_TARGET}. ID: {result.inserted_id}")

        return {
            "status": "success",
            "message": f"Documento {payload.requestId} elaborato",
            "target": DB_TARGET,
            "inserted_id": str(result.inserted_id)
        }

    except Exception as e:
        print(f"❌ Errore inserimento su {DB_TARGET}: {e}")
        raise HTTPException(status_code=500, detail=f"Errore generico: {str(e)}")

# ==============================================================================
# --- ENDPOINT DI LETTURA (GET) ---
# ==============================================================================
@app.get("/leggi/{country}")
async def leggi_fatture(country: str = Path(..., description="Filtra per paese (es. BE)")):
    """
    Restituisce tutti i documenti presenti nel database scelto, filtrati per country.
    """
    if collection is None:
        raise HTTPException(status_code=500, detail="Database non configurato o non raggiungibile.")

    try:
        # Cerca tutti i documenti che hanno il campo "country" uguale a quello passato
        # Usiamo list() per convertire il cursore in una lista
        documenti = list(collection.find({"country": country}))
        
        # Convertiamo l'ObjectId in stringa per poterlo restituire come JSON
        for doc in documenti:
            doc["_id"] = str(doc["_id"])
            
        return {
            "status": "success",
            "target": DB_TARGET,
            "count": len(documenti),
            "data": documenti
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Errore durante la lettura: {str(e)}")

# (Opzionale) Endpoint per leggere TUTTI i documenti senza filtro
@app.get("/leggi_tutti")
async def leggi_tutti():
    if collection is None:
        raise HTTPException(status_code=500, detail="Database non configurato.")
    try:
        documenti = list(collection.find().limit(50)) # Limitiamo a 50 per non sovraccaricare
        for doc in documenti:
            doc["_id"] = str(doc["_id"])
        return {"count": len(documenti), "data": documenti}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    
    
    # ==============================================================================
# --- ENDPOINT GET: LISTA DELLE COUNTRY UNICHE ---
# ==============================================================================
@app.get("/countries")
async def get_countries():
    """
    Restituisce una lista di tutte le country uniche presenti nel database.
    """
    if collection is None:
        raise HTTPException(status_code=500, detail="Database non configurato o non raggiungibile.")

    try:
        # 'distinct' è un'operazione nativa di MongoDB che estrae i valori unici di un campo
        countries = collection.distinct("country")
        
        # Rimuoviamo eventuali valori None (se qualche documento non aveva il campo country)
        countries = [c for c in countries if c is not None]
        
        return {
            "status": "success",
            "target": DB_TARGET,
            "total": len(countries),
            "countries": countries
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Errore durante l'estrazione: {str(e)}")
    
    # ==============================================================================
# --- ENDPOINT GET: GRAFICO A TORTA PER COUNTRY E STATUS ---
# ==============================================================================
import io
import matplotlib
matplotlib.use('Agg')  # Backend non interattivo obbligatorio per Render
import matplotlib.pyplot as plt
from fastapi.responses import StreamingResponse

# ==============================================================================
# --- ENDPOINT GET: GRAFICO A TORTA O BARRE (COUNTRY + STATUS) ---
# ==============================================================================
@app.get("/grafico")
async def get_grafico():
    """
    Genera un grafico basato sui documenti nel database.
    Raggruppa i dati per 'country' e 'status'.
    Se le combinazioni sono <= 10, usa una torta; altrimenti usa barre orizzontali.
    """
    if collection is None:
        raise HTTPException(status_code=500, detail="Database non configurato.")

    try:
        # 1. Aggregazione MongoDB: raggruppa per country e status
        pipeline = [
            {
                "$group": {
                    "_id": {"country": "$country", "status": "$status"}, 
                    "count": {"$sum": 1}
                }
            },
            {"$sort": {"count": -1}}  # Ordina dalla combinazione più frequente
        ]
        risultati = list(collection.aggregate(pipeline))

        if not risultati:
            raise HTTPException(status_code=404, detail="Nessun dato trovato per generare il grafico.")

        # 2. Prepara etichette e valori
        labels = [f"{r['_id']['country']} - {r['_id']['status']}" for r in risultati]
        sizes = [r["count"] for r in risultati]

        # 3. Crea il grafico (Torta se <= 10, altrimenti Barre)
        plt.figure(figsize=(10, 6))
        
        if len(labels) <= 10:
            # Grafico a torta
            plt.pie(sizes, labels=labels, autopct='%1.1f%%', startangle=140, colors=plt.cm.Paired.colors)
            plt.title(f"Distribuzione per Country e Status (Target: {DB_TARGET})")
            plt.axis('equal')
        else:
            # Grafico a barre orizzontali (più leggibile per molte categorie)
            plt.barh(labels, sizes, color=plt.cm.Paired.colors)
            plt.xlabel("Numero di documenti")
            plt.title(f"Distribuzione per Country e Status (Target: {DB_TARGET})")
            plt.gca().invert_yaxis() # Mette la barra più lunga in alto

        plt.tight_layout() # Evita che le etichette vengano tagliate

        # 4. Salva in memoria e restituisci
        buf = io.BytesIO()
        plt.savefig(buf, format='png', bbox_inches='tight', dpi=100)
        buf.seek(0)
        plt.close()

        return StreamingResponse(buf, media_type="image/png")

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Errore durante la generazione del grafico: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Errore durante la generazione del grafico: {str(e)}")
    
# ==============================================================================
# --- CONFIGURAZIONE AVVIO ---
# ==============================================================================
if __name__ == "__main__":
    port = int(os.getenv("PORT", 8080))
    host = "0.0.0.0" if "RENDER" in os.environ else "127.0.0.1"
    
    print(f"🚀 Avvio del server su http://{host}:{port}")
    uvicorn.run(app, host=host, port=port)