from fastapi import APIRouter, HTTPException, Body, Path
from database import db
from utils import flatten_dict, find_key_in_dict
import datetime
import re

router = APIRouter()

# La lista delle country ammesse
allowed_collections = [
    "eInvoiceBelgium", "eInvoiceMalaysia", "eInvoiceSaudiArabia", "eInvoiceTurkey", 
    "eInvoiceGermany", "eInvoiceGreek", "eInvoicePoland", "eInvoiceRomanian", "eInvoiceFrance"
]
allowed_countries = [c.replace("eInvoice", "") for c in allowed_collections if c.startswith("eInvoice")]

@router.post("/inserisci/{country}")
async def inserisci_fattura(country: str = Path(...), payload: dict = Body(...)):
    if db is None: raise HTTPException(status_code=500, detail="DB non configurato.")
    if country not in allowed_countries: raise HTTPException(status_code=400, detail="Country errata.")

    request_id = payload.get("requestId")
    if not request_id or not re.match(r"^\d{3}-\d{3}-\d{3}-\d{3}-\d{13}-\d{5}$", str(request_id)):
        raise HTTPException(status_code=400, detail="requestId errato o assente.")

    if find_key_in_dict(payload, "payableReceivable") is None:
        raise HTTPException(status_code=400, detail="payableReceivable assente.")

    try:
        documento_flat = flatten_dict(payload)
        documento_flat["country"] = country
        now = datetime.datetime.now(datetime.timezone.utc).astimezone()
        timestamp_str = now.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + now.strftime("%z")
        documento_flat["timestamp"] = timestamp_str[:-2] + ":" + timestamp_str[-2:]
        
        result = db["anomalie"].insert_one(documento_flat)
        return {"status": "success", "inserted_id": str(result.inserted_id)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/leggi/{country}")
async def leggi_fatture(country: str = Path(...)):
    if db is None: raise HTTPException(status_code=500, detail="DB non configurato.")
    if country not in allowed_countries: raise HTTPException(status_code=400, detail="Country errata.")
    
    documenti = list(db["anomalie"].find({"country": country}).limit(100))
    for doc in documenti: doc["_id"] = str(doc["_id"])
    return {"status": "success", "count": len(documenti), "data": documenti}