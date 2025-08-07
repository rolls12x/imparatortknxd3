from flask import Flask, request, jsonify
from pymongo import MongoClient
import datetime
from app import app as application


app = Flask(__name__)

# MongoDB bağlantısı
client = MongoClient(
    "mongodb+srv://tokensite:itGNtILVelP9Cjsh@cluster0.b3jly4z.mongodb.net/?retryWrites=true&w=majority",
    tls=True,
    tlsAllowInvalidCertificates=True
)

db = client["token_panel"]
tokens_col = db["tokens"]

# Token ekleme endpointi
@app.route("/ekle", methods=["POST"])
def ekle_token():
    data = request.get_json()
    token = data.get("token")
    if not token:
        return jsonify({"success": False, "message": "Token boş olamaz"}), 400

    tokens_col.insert_one({
        "token": token,
        "eklenme_tarihi": datetime.datetime.utcnow()
    })

    return jsonify({"success": True, "message": "Token başarıyla eklendi"}), 200

# Test için basit endpoint
@app.route("/", methods=["GET"])
def home():
    return "Token paneli çalışıyor!"
