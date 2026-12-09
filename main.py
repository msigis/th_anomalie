from fastapi import FastAPI
from contextlib import asynccontextmanager
from database import db
from routers.anomalie import router as anomalie_router
from routers.stats import router as stats_router
from routers.email import router as email_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    if db is not None:
        if "email_configs" not in db.list_collection_names():
            print("⚠️ Collezione 'email_configs' non trovata. Creazione in corso...")
            allowed_collections = ["eInvoiceBelgium", "eInvoiceMalaysia", "eInvoiceSaudiArabia", "eInvoiceTurkey", "eInvoiceGermany", "eInvoiceGreek", "eInvoicePoland", "eInvoiceRomanian", "eInvoiceFrance"]
            allowed_countries = [c.replace("eInvoice", "") for c in allowed_collections if c.startswith("eInvoice")]
            default_config = {
                "user": "Marco",
                "email": "gianmarco.sigismondi@gmail.com",
                "to": ["gianmarco.sigismondi@gmail.com"],
                "subject": "Report Anomalie",
                "body": "In allegato i grafici (mensile e giornaliero) e i JSON di oggi.",
                "country": allowed_countries
            }
            db["email_configs"].insert_one(default_config)
            print("✅ Collezione 'email_configs' creata e popolata.")
    yield
    print("🛑 Server in spegnimento...")

app = FastAPI(lifespan=lifespan)

# Collega i router
app.include_router(anomalie_router, tags=["Anomalie"])
app.include_router(stats_router, tags=["Statistiche"])
app.include_router(email_router, tags=["Email"])

if __name__ == "__main__":
    import uvicorn
    import os
    port = int(os.getenv("PORT", 8080))
    host = "0.0.0.0" if "RENDER" in os.environ else "127.0.0.1"
    uvicorn.run(app, host=host, port=port)