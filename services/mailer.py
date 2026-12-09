import os
import base64
import zipfile
import io
import httpx

def invia_email_report(config: dict, country: str, grafico_mensile: bytes, grafico_giornaliero: bytes, json_bytes: bytes, mese: str, giorno: str):
    BREVO_API_KEY = os.getenv("BREVO_API_KEY", "")
    if not BREVO_API_KEY:
        print(f"⚠️ BREVO_API_KEY non configurata. Salto invio per {country}.")
        return

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        zip_file.writestr(f"anomalie_{country}_{giorno}.json", json_bytes)
    zip_buffer.seek(0)
    zip_bytes = zip_buffer.getvalue()

    def to_base64(data: bytes) -> str:
        return base64.b64encode(data).decode('utf-8')

    html_content = f"""
    <html>
    <body style="font-family: Arial, sans-serif; color: #333; max-width: 600px; margin: auto;">
        <h2 style="color: #2c3e50;">Report Anomalie - {country}</h2>
        <p>{config['body']}</p>
        <p><strong>Country:</strong> {country}<br>
           <strong>Periodo Mensile:</strong> {mese}<br>
           <strong>Periodo Giornaliero:</strong> {giorno}</p>
        <h3>📎 Allegati</h3>
        <ul>
            <li><strong>grafico_mensile_{country}.png</strong></li>
            <li><strong>grafico_giornaliero_{country}.png</strong></li>
            <li><strong>anomalie_{country}_{giorno}.zip</strong> (contiene il JSON)</li>
        </ul>
    </body>
    </html>
    """

    payload = {
        "sender": {"name": "TrustHub Report", "email": config["email"]},
        "to": [{"email": email} for email in config["to"]],
        "subject": f"{config['subject']} - {country} ({mese})",
        "htmlContent": html_content,
        "attachment": [
            {"content": to_base64(grafico_mensile), "name": f"grafico_mensile_{country}.png"},
            {"content": to_base64(grafico_giornaliero), "name": f"grafico_giornaliero_{country}.png"},
            {"content": to_base64(zip_bytes), "name": f"anomalie_{country}_{giorno}.zip"}
        ]
    }

    headers = {"accept": "application/json", "content-type": "application/json", "api-key": BREVO_API_KEY}

    try:
        response = httpx.post("https://api.brevo.com/v3/smtp/email", json=payload, headers=headers)
        if response.status_code == 201:
            print(f"✅ Email inviata per {country} a {config['to']}")
        else:
            print(f"❌ Errore Brevo: {response.status_code} - {response.text}")
    except Exception as e:
        print(f"❌ Errore di rete: {e}")