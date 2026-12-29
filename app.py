from flask import Flask, request, jsonify
import pika
import json
import os
import logging
from datetime import datetime, timezone
import hvac

app = Flask(__name__)

# ==========================================
# 1. KONFIGURASI JSON STRUCTURED LOGGING
# ==========================================

class JsonFormatter(logging.Formatter):
    def format(self, record):
        log_data = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "event": getattr(record, "event", "application_event"),
            "message": record.getMessage()
        }

        if hasattr(record, "error_type"):
            log_data["error_type"] = record.error_type

        return json.dumps(log_data, ensure_ascii=False)


logger = logging.getLogger("layanan_surat")
logger.setLevel(logging.INFO)
logger.handlers.clear()

console_handler = logging.StreamHandler()
console_handler.setFormatter(JsonFormatter())

logger.addHandler(console_handler)
logger.propagate = False


# ==========================================
# 2. KONFIGURASI RABBITMQ
# ==========================================

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
QUEUE_NAME = "surat_queue"


# ==========================================
# 3. INTEGRASI HASHICORP VAULT
# ==========================================

VAULT_SECRETS = {}


def muat_secret_vault():

    try:
        client = hvac.Client(
            url=os.getenv("VAULT_ADDR"),
            token=os.getenv("VAULT_TOKEN")
        )

        # Memeriksa autentikasi Vault
        if not client.is_authenticated():
            raise RuntimeError("Autentikasi Vault gagal")

        # Membaca secret database
        database_secret = client.secrets.kv.v2.read_secret_version(
            path="surat-akademik/database",
            mount_point="secret",
            raise_on_deleted_version=True
        )["data"]["data"]

        # Membaca secret digital signature
        signature_secret = client.secrets.kv.v2.read_secret_version(
            path="surat-akademik/digital-signature",
            mount_point="secret",
            raise_on_deleted_version=True
        )["data"]["data"]

        # Menyimpan secret dalam memori aplikasi
        VAULT_SECRETS["database"] = database_secret
        VAULT_SECRETS["digital_signature"] = signature_secret

        logger.info(
            "Secret Vault berhasil dimuat",
            extra={"event": "vault_secrets_loaded"}
        )

    except Exception as error:
        logger.error(
            "Gagal menghubungkan atau membaca secret dari Vault",
            extra={
                "event": "vault_connection_failed",
                "error_type": type(error).__name__
            }
        )
        raise RuntimeError("Inisialisasi Vault gagal") from error


# ==========================================
# 4. FUNGSI MENGIRIM PESAN KE RABBITMQ
# ==========================================

def kirim_ke_rabbitmq(data):

    connection = None

    try:
        credentials = pika.PlainCredentials(
            os.getenv("RABBITMQ_USER", "surat_app"),
            os.getenv("RABBITMQ_PASS", "SuratApp123!")
        )

        connection = pika.BlockingConnection(
            pika.ConnectionParameters(
                host=RABBITMQ_HOST,
                port=5672,
                credentials=credentials,
                heartbeat=60
            )
        )

        channel = connection.channel()

        channel.queue_declare(
            queue=QUEUE_NAME,
            durable=True
        )

        channel.confirm_delivery()

        channel.basic_publish(
            exchange="",
            routing_key=QUEUE_NAME,
            body=json.dumps(data),
            properties=pika.BasicProperties(
                delivery_mode=2,
                content_type="application/json"
            )
        )

        logger.info(
            "Pesan berhasil dikirim ke RabbitMQ",
            extra={"event": "rabbitmq_publish_success"}
        )

        return True

    except pika.exceptions.AMQPError as error:
        logger.error(
            "Pengiriman pesan ke RabbitMQ gagal",
            extra={
                "event": "rabbitmq_publish_failed",
                "error_type": type(error).__name__
            }
        )
        return False

    except OSError as error:
        logger.error(
            "Koneksi RabbitMQ gagal",
            extra={
                "event": "rabbitmq_connection_failed",
                "error_type": type(error).__name__
            }
        )
        return False

    finally:
        if connection and connection.is_open:
            connection.close()


# ==========================================
# 5. ENDPOINT PERMINTAAN SURAT
# ==========================================

@app.route("/request-surat", methods=["POST"])
def request_surat():

    data = request.get_json(silent=True)

    # Validasi JSON
    if not data:
        return jsonify({
            "status": "error",
            "message": "Data JSON tidak ditemukan"
        }), 400

    nim = data.get("nim")
    jenis_surat = data.get("jenis_surat")

    # Validasi data
    if not nim or not jenis_surat:
        return jsonify({
            "status": "error",
            "message": "NIM dan jenis surat wajib diisi"
        }), 400

    # Validasi jenis surat
    jenis_valid = [
        "Surat Aktif Kuliah",
        "Surat Pengantar PKL"
    ]

    if jenis_surat not in jenis_valid:
        return jsonify({
            "status": "error",
            "message": "Jenis surat tidak valid"
        }), 400

    # Menyiapkan data untuk RabbitMQ
    pesan = {
        "nim": nim,
        "jenis_surat": jenis_surat
    }

    # Mengirim pesan ke antrean
    berhasil = kirim_ke_rabbitmq(pesan)

    if not berhasil:
        return jsonify({
            "status": "error",
            "message": "Gagal mengirim permintaan ke RabbitMQ"
        }), 503

    return jsonify({
        "status": "success",
        "message": "Permintaan surat berhasil dikirim ke antrean",
        "data": pesan
    }), 200


# ==========================================
# 6. MENJALANKAN FLASK
# ==========================================

if __name__ == "__main__":

    # Memuat secret dari Vault sebelum aplikasi berjalan
    muat_secret_vault()

    logger.info(
        "Aplikasi layanan surat akademik dimulai",
        extra={"event": "application_started"}
    )

    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False
    )