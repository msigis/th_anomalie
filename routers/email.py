from fastapi import APIRouter, HTTPException, BackgroundTasks
from database import db
from models import EmailConfig
from services.mailer import invia_email_report
import datetime
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import io
import json

router = APIRouter()

@router.post("/email-config")
async def create_email_config(config: EmailConfig):
    if db is None: raise HTTPException(status_code=500, detail="DB non configurato.")
    result = db["email_configs"].insert_one(config.model_dump())
    return {"status": "success", "inserted_id": str(result.inserted_id)}

@router.post("/invia-grafici")
async def invia_grafici(background_tasks: BackgroundTasks):
    if db is None: raise HTTPException(status_code=500, detail="DB non configurato.")
    
    configs = list(db["email_configs"].find())
    if not configs: raise HTTPException(status_code=404, detail="Nessuna configurazione trovata.")
    
    adesso = datetime.datetime.now()
    mese_corrente = adesso.strftime("%B %Y")
    giorno_corrente = adesso.strftime("%Y-%m-%d")
    anno, mese = adesso.year, adesso.month
    
    for config in configs:
        for country in config.get("country", []):
            regex_mese = f"^{anno}-{mese:02d}"
            regex_giorno = f"^{giorno_corrente}"
            
            # Dati mensili
            pipeline_mese = [{"$match": {"country": country, "timestamp": {"$regex": regex_mese}}}, {"$group": {"_id": "$status", "count": {"$sum": 1}}}]
            risultati_mese = list(db["anomalie"].aggregate(pipeline_mese))
            
            # Dati giornalieri
            pipeline_giorno = [{"$match": {"country": country, "timestamp": {"$regex": regex_giorno}}}, {"$group": {"_id": "$status", "count": {"$sum": 1}}}]
            risultati_giorno = list(db["anomalie"].aggregate(pipeline_giorno))
            
            if not risultati_mese and not risultati_giorno: continue
            
            # Estrai JSON
            documenti_giorno = list(db["anomalie"].find({"country": country, "timestamp": {"$regex": regex_giorno}}))
            for doc in documenti_giorno: doc["_id"] = str(doc["_id"])
            json_bytes = json.dumps(documenti_giorno, indent=4, ensure_ascii=False).encode('utf-8')

            # Genera grafici
            grafico_mensile = b""
            if risultati_mese:
                labels = [r["_id"] for r in risultati_mese]
                sizes = [r["count"] for r in risultati_mese]
                plt.figure(figsize=(8, 6)); plt.pie(sizes, labels=labels, autopct='%1.1f%%'); plt.axis('equal')
                buf = io.BytesIO(); plt.savefig(buf, format='png', bbox_inches='tight'); grafico_mensile = buf.getvalue(); plt.close()

            grafico_giornaliero = b""
            if risultati_giorno:
                labels = [r["_id"] for r in risultati_giorno]
                sizes = [r["count"] for r in risultati_giorno]
                plt.figure(figsize=(8, 6)); plt.pie(sizes, labels=labels, autopct='%1.1f%%'); plt.axis('equal')
                buf = io.BytesIO(); plt.savefig(buf, format='png', bbox_inches='tight'); grafico_giornaliero = buf.getvalue(); plt.close()

            background_tasks.add_task(invia_email_report, config, country, grafico_mensile, grafico_giornaliero, json_bytes, mese_corrente, giorno_corrente)
            
    return {"status": "success", "message": "Invio avviato in background."}