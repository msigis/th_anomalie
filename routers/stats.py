from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from database import db
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import io

router = APIRouter()

@router.get("/countries")
async def get_countries():
    if db is None: raise HTTPException(status_code=500, detail="DB non configurato.")
    countries = [c for c in db["anomalie"].distinct("country") if c]
    return {"status": "success", "total": len(countries), "countries": countries}

@router.get("/countries/count")
async def get_countries_count():
    if db is None: raise HTTPException(status_code=500, detail="DB non configurato.")
    pipeline = [{"$group": {"_id": "$country", "count": {"$sum": 1}}}, {"$sort": {"count": -1}}]
    risultati = list(db["anomalie"].aggregate(pipeline))
    counts = {r["_id"]: r["count"] for r in risultati if r["_id"]}
    return {"status": "success", "total_documents": sum(counts.values()), "counts_by_country": counts}

@router.get("/grafico")
async def get_grafico():
    if db is None: raise HTTPException(status_code=500, detail="DB non configurato.")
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
    
    buf = io.BytesIO()
    plt.savefig(buf, format='png', bbox_inches='tight', dpi=100)
    buf.seek(0)
    plt.close()
    return StreamingResponse(buf, media_type="image/png")