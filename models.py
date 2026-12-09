from pydantic import BaseModel, Extra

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