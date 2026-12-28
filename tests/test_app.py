from flask import Flask, jsonify, request


def create_test_app():
    app = Flask(__name__)

    @app.post("/request-surat")
    def request_surat():
        data = request.get_json(silent=True) or {}
        nim = str(data.get("nim", "")).strip()
        jenis = str(data.get("jenis_surat", "")).strip()

        if not nim or jenis not in {"aktif kuliah", "PKL"}:
            return jsonify({"error": "nim dan jenis_surat wajib valid"}), 400

        return jsonify({
            "status": "queued",
            "nim": nim,
            "jenis_surat": jenis,
        }), 202

    return app


def test_request_surat_valid():
    client = create_test_app().test_client()
    res = client.post(
        "/request-surat",
        json={"nim": "2410120023", "jenis_surat": "aktif kuliah"},
    )
    assert res.status_code == 202
    assert res.get_json()["status"] == "queued"


def test_request_surat_invalid():
    client = create_test_app().test_client()
    res = client.post(
        "/request-surat",
        json={"nim": "", "jenis_surat": "tidak_ada"},
    )
    assert res.status_code == 400