# =========================================
# PhoenixStore - Gelişmiş Token Yönetim Paneli Backend
# Tüm bölümler entegre edilmiş sürüm
# =========================================

from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
from flask_jwt_extended import JWTManager, jwt_required, create_access_token, get_jwt_identity
from pymongo import MongoClient
import requests
from datetime import datetime, timezone
import threading
import websocket
import json
import time
import ssl
import logging
import random

# ==== FLASK CONFIG ====
app = Flask(__name__)
app.config["JWT_SECRET_KEY"] = "supersecretkey"
CORS(app)
jwt = JWTManager(app)

# Werkzeug loglarını azalt
log = logging.getLogger('werkzeug')
log.setLevel(logging.ERROR)

# ==== MONGODB ====
client = MongoClient(
    "mongodb+srv://tokensite:itGNtILVelP9Cjsh@cluster0.b3jly4z.mongodb.net/?retryWrites=true&w=majority",
    tls=True,
    tlsAllowInvalidCertificates=True  # Bazı sunucularda gerekli (özellikle Render Free planlarda)
)

db = client["token_panel"]
tokens_col = db["tokens"]
users_col = db["users"]
logs_col = db["logs"]


# =========================================
# Yardımcı Fonksiyonlar
# =========================================

def get_token_user(token, proxy=None):
    headers = {"Authorization": token}
    proxies = None
    if proxy:
        proxies = {"http": proxy, "https": proxy}
    try:
        r = requests.get("https://discord.com/api/v10/users/@me", headers=headers, proxies=proxies, timeout=10)
        if r.status_code == 200:
            data = r.json()
            return {
                "valid": True,
                "username": f"{data['username']}#{data['discriminator']}",
                "id": data["id"]
            }
    except:
        pass
    return {"valid": False, "username": None, "id": None}

# =========================================
# Discord Gateway Bağlantı Fonksiyonları
# =========================================
def heartbeat(ws, interval):
    while True:
        time.sleep(interval / 1000)
        try:
            ws.send(json.dumps({"op": 1, "d": None}))
        except:
            break

def connect_to_gateway(token, guild_id, channel_id, mute=False, deaf=True, status="online", custom_status=None, emoji=None):
    while True:  # reconnect loop
        try:
            ws = websocket.WebSocket()
            ws.connect("wss://gateway.discord.gg/?v=10&encoding=json", sslopt={"cert_reqs": ssl.CERT_NONE})

            hello = json.loads(ws.recv())
            threading.Thread(target=heartbeat, args=(ws, hello['d']['heartbeat_interval']), daemon=True).start()

            identify = {
                "op": 2,
                "d": {
                    "token": token,
                    "capabilities": 253,
                    "properties": {
                        "os": "Windows",
                        "browser": "Chrome",
                        "device": "",
                        "system_locale": "tr-TR",
                        "browser_user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                        "browser_version": "115.0.0.0",
                        "os_version": "10"
                    },
                    "presence": {
                        "status": status,
                        "since": 0,
                        "activities": [],
                        "afk": False
                    },
                    "compress": False,
                    "client_state": {
                        "guild_hashes": {},
                        "highest_last_message_id": "0",
                        "read_state_version": 0,
                        "user_guild_settings_version": -1
                    }
                }
            }
            ws.send(json.dumps(identify))

            while True:
                event = json.loads(ws.recv())
                if event.get("t") == "READY":
                    break

            # Ses kanalına bağlan
            voice_state_update = {
                "op": 4,
                "d": {
                    "guild_id": guild_id,
                    "channel_id": channel_id,
                    "self_mute": mute,
                    "self_deaf": deaf
                }
            }
            ws.send(json.dumps(voice_state_update))

            # Kişisel durum ayarla
            if custom_status:
                activity = {
                    "name": "Custom Status",
                    "type": 4,
                    "state": custom_status
                }
                if emoji:
                    activity["emoji"] = {"name": emoji}
                presence_update = {
                    "op": 3,
                    "d": {
                        "since": None,
                        "activities": [activity],
                        "status": status,
                        "afk": False
                    }
                }
                ws.send(json.dumps(presence_update))

            # Sonsuz döngü bağlantı açık kalsın
            while True:
                _ = ws.recv()

        except Exception as e:
            print(f"[Reconnect] {token[:10]}... bağlantı koptu, yeniden bağlanıyor...")
            time.sleep(5)  # reconnect delay
            continue

# =========================================
# API ROUTES
# =========================================

@app.route("/")
def home():
    return render_template("index.html")

@app.route("/auth/register", methods=["POST"])
def register():
    if users_col.count_documents({}) > 0:
        return jsonify({"msg": "Kayıt kapalı"}), 403
    data = request.get_json()
    users_col.insert_one({
        "username": data["username"],
        "password": data["password"]
    })
    return jsonify({"msg": "Admin oluşturuldu."})

@app.route("/auth/login", methods=["POST"])
def login():
    data = request.get_json()
    user = users_col.find_one({"username": data["username"], "password": data["password"]})
    if user:
        token = create_access_token(identity=user["username"])
        return jsonify(access_token=token)
    return jsonify({"msg": "Hatalı giriş"}), 401

@app.route("/api/add-token", methods=["POST"])
@jwt_required()
def add_token():
    current_user = get_jwt_identity()
    tokens = request.json.get("tokens", [])
    for t in tokens:
        user_info = get_token_user(t)
        tokens_col.insert_one({
            "token": t,
            "valid": user_info["valid"],
            "username": user_info["username"],
            "user_id": user_info["id"],
            "added_by": current_user,
            "added_at": datetime.utcnow().isoformat()
        })
    return jsonify({"status": "Tokenler eklendi."})

@app.route("/api/delete-token", methods=["POST"])
@jwt_required()
def delete_token():
    tokens_to_delete = request.json.get("tokens", [])
    if not tokens_to_delete:
        return jsonify({"msg": "Silinecek token yok"}), 400
    for t in tokens_to_delete:
        tokens_col.delete_one({"token": t})
    return jsonify({"status": "✅ Seçilen token(ler) silindi."})

@app.route("/api/tokens", methods=["GET"])
@jwt_required()
def get_tokens():
    return jsonify(list(tokens_col.find({}, {"_id": 0})))

@app.route("/api/join-voice", methods=["POST"])
@jwt_required()
def join_voice():
    data = request.get_json()

    # ✅ valid durumu güncelle
    user_info = get_token_user(data["token"])
    tokens_col.update_one(
        {"token": data["token"]},
        {"$set": {"valid": user_info["valid"], "username": user_info["username"]}}
    )

    threading.Thread(
        target=connect_to_gateway,
        args=(
            data["token"],
            data["server_id"],
            data["channel_id"],
            data.get("mute", False),
            data.get("deaf", True),
            data.get("status", "online"),
            data.get("custom_status"),
            data.get("emoji")
        ),
        daemon=True
    ).start()

    logs_col.insert_one({
        "token": data["token"],
        "server_id": data["server_id"],
        "channel_id": data["channel_id"],
        "timestamp": datetime.utcnow().isoformat()
    })

    return jsonify({"status": "Ses kanalına katılım başlatıldı."})

@app.route("/api/validate-all-tokens", methods=["GET"])
@jwt_required()
def validate_all_tokens():
    tokens = tokens_col.find({})
    results = []

    for token_doc in tokens:
        token = token_doc["token"]
        headers = {"Authorization": token}
        try:
            r = requests.get("https://discord.com/api/v10/users/@me", headers=headers, timeout=10)
            is_valid = r.status_code == 200
        except:
            is_valid = False

        tokens_col.update_one({"token": token}, {"$set": {"valid": is_valid}})
        results.append({
            "token": token[:15] + "...",
            "valid": is_valid
        })

    return jsonify(results)

@app.route("/api/token-info", methods=["POST"])
@jwt_required()
def token_info():
    token = request.json.get("token")
    headers = {"Authorization": token}
    r = requests.get("https://discord.com/api/v10/users/@me", headers=headers)

    if r.status_code != 200:
        return jsonify({"valid": False, "msg": "Geçersiz token"}), 400

    data = r.json()
    return jsonify({
        "valid": True,
        "username": f"{data['username']}#{data['discriminator']}",
        "id": data["id"],
        "email": data.get("email"),
        "phone": data.get("phone"),
        "verified": data.get("verified"),
        "mfa_enabled": data.get("mfa_enabled"),
        "premium_type": data.get("premium_type"),
        "created_at": int(((int(data["id"]) >> 22) + 1420070400000) / 1000)
    })

@app.route("/api/test-token", methods=["POST"])
@jwt_required()
def test_token():
    token = request.json.get("token")
    headers = {"Authorization": token}

    try:
        r = requests.get("https://discord.com/api/v10/users/@me", headers=headers, timeout=10)
        return jsonify({
            "status_code": r.status_code,
            "rate_limited": True if r.status_code == 429 else False,
            "response": r.text
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/update-presence", methods=["POST"])
@jwt_required()
def update_presence_api():
    data = request.get_json()
    threading.Thread(
        target=connect_to_gateway,
        args=(data["token"], None, None, False, True, data.get("status", "online"), data.get("custom_state"), data.get("emoji_name")),
        daemon=True
    ).start()
    return jsonify({"status": "Durum güncelleme gönderildi."})

@app.route("/api/send-message", methods=["POST"])
@jwt_required()
def api_send_message():
    data = request.get_json()
    url = f"https://discord.com/api/v10/channels/{data['channel_id']}/messages"
    headers = {"Authorization": data["token"], "Content-Type": "application/json"}
    r = requests.post(url, headers=headers, json={"content": data["content"]})
    if r.status_code in (200, 201):
        return jsonify({"status": "Mesaj gönderildi."})
    return jsonify({"msg": "Mesaj gönderilemedi."}), 500

@app.route("/api/logs", methods=["GET"])
@jwt_required()
def get_logs():
    logs = list(logs_col.find({}, {"_id": 0}).sort("timestamp", -1).limit(20))
    logs.reverse()
    return jsonify(logs)

# ==== APP START ====

@app.route('/')
def index():
    return render_template('index.html')

if __name__ == '__main__':
    app.run()

