from flask import Flask, request, jsonify
from flask_cors import CORS
from database.db import (initialize_db, save_options_brief, save_analysis_snapshot,
                         get_record, canonical_hash, log_export)
from utils.input_validator import validate_ticker
from utils.logger import get_logger

import os
import re
import hashlib
from datetime import datetime
from functools import wraps
from flask import Response, send_from_directory

app = Flask(__name__)
CORS(app)
logger = get_logger(__name__)

initialize_db()

USERS = {
    "user1": os.getenv("SCORPIUS_PASS_USER1", ""),
    "user2": os.getenv("SCORPIUS_PASS_USER2", "")
}

def requires_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if request.remote_addr in ("127.0.0.1", "::1"):
            return f(*args, **kwargs)
        auth = request.authorization
        if not auth or not USERS.get(auth.username) or USERS.get(auth.username) != auth.password:
            return Response('Login required', 401,
                {'WWW-Authenticate': 'Basic realm="Scorpius AI"'})
        return f(*args, **kwargs)
    return decorated

@app.route("/", methods=["GET"])
@requires_auth
def serve_frontend():
    return send_from_directory("frontend", "index.html")


def _get_alternatives(result, raw):
    """
    Always return the 3 strongest alternatives on first run.
    Sorted by combined score (probability x edge ratio).
    Never shown on alt runs — handled by is_alt flag.
    """
    try:
        alternatives = result.get("alternatives", [])
        if not alternatives:
            return []
        sorted_alts = sorted(alternatives, key=lambda x: x.get("score", 0), reverse=True)
        return sorted_alts[:3]
    except:
        return []


@app.route("/health", methods=["GET"])
@requires_auth
def health():
    return jsonify({"status": "ok", "message": "Scorpius AI API running"})


@app.route("/analyze", methods=["POST"])
@requires_auth
def analyze():
    try:
        data = request.get_json()
        ticker = validate_ticker(data.get("ticker", ""))
        logger.info(f"API: full analysis requested for {ticker}")

        from orchestrator import run_full_analysis
        from agents.report_agent import run_report_agent

        results = run_full_analysis(ticker)
        report = run_report_agent(results)

        response = {
            "success": True,
            "ticker": ticker,
            "generated_at": results["timestamp"],
            "elapsed_seconds": results["elapsed_seconds"],
            "report": {
                "executive_summary": report["executive_summary"],
                "key_findings": report["key_findings"],
                "areas_of_concern": report["areas_of_concern"],
                "macro_context": report["macro_context"],
                "disclaimer": report["disclaimer"]
            },
            "agent_scores": {
                "sentiment": results["sentiment"]["sentiment_score"],
                "technical": results["technical"]["technical_rating"],
                "macro": results["macro"]["macro_environment"],
                "risk": results["risk"]["risk_rating"]
            }
        }

        # Persist exactly what the user is shown, so it can be exported later
        content_hash = save_analysis_snapshot(results["analysis_id"], response)
        response["record"] = {"kind": "analysis", "id": results["analysis_id"], "hash": content_hash}
        return jsonify(response)

    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        logger.error(f"API error: {e}")
        return jsonify({"success": False, "error": "Analysis failed. Please try again."}), 500


@app.route("/options", methods=["POST"])
@requires_auth
def options():
    try:
        data = request.get_json()
        ticker = validate_ticker(data.get("ticker", ""))

        strike_raw = data.get("strike")
        if not strike_raw:
            return jsonify({"success": False, "error": "Strike price is required"}), 400
        strike = float(strike_raw)

        days = int(data.get("days"))
        direction = data.get("direction", "put").lower()
        action = data.get("action", "buy").strip().lower()
        is_alt = data.get("is_alt", False)

        if action not in ["buy", "sell"]:
            return jsonify({"success": False, "error": "Action must be buy or sell"}), 400

        if direction not in ["put", "call"]:
            return jsonify({"success": False, "error": "Direction must be put or call"}), 400

        logger.info(f"API: options context requested for {ticker} ${strike} {direction} {days}d")

        from orchestrator import run_full_analysis
        from agents.options_context_agent import run_options_agent

        results = run_full_analysis(ticker)
        result = run_options_agent(ticker, strike, days, direction, other_agents=results, action=action)

        raw = result["raw_data"]

        response = {
            "success": True,
            "ticker": ticker,
            "generated_at": results["timestamp"],
            "contract": {
                "strike": raw["strike"],
                "direction": raw["direction"],
                "action": action,
                "days_to_exp": raw["days_to_exp"],
                "current_price": raw["current_price"],
                "required_move_pct": raw["required_move_pct"],
                "expected_move_pct": raw["expected_move_pct"]
            },
            "analysis": {
                "signal_score": result["signal_score"],
                "historical_probability": result["historical_probability"],
                "edge_ratio": result["edge_ratio"],
                "edge_rating": result["edge_rating"],
                "bottom_line": result["bottom_line"],
                "signal_breakdown": result["signal_breakdown"],
                "time_decay_note": result["time_decay_note"],
                "key_conflict": result["key_conflict"],
                "credit_received": result.get("credit_received"),
                "breakeven_price": result.get("breakeven_price"),
                "assignment_risk": result.get("assignment_risk"),
                "expire_worthless_probability": result.get("expire_worthless_probability"),
                "loss_profile": result.get("loss_profile"),
                # Alternatives are ranked for buyers — don't return them on sell runs
                "alternatives": [] if (is_alt or action == "sell") else _get_alternatives(result, raw),
                "opposite_context": [] if (is_alt or action == "sell") else result.get("opposite_context", []),
                "opposite_direction": result.get("opposite_direction", "")
            },
            "agent_scores": {
                "sentiment": results["sentiment"]["sentiment_score"],
                "technical": results["technical"]["technical_rating"],
                "macro": results["macro"]["macro_environment"],
                "risk": results["risk"]["risk_rating"]
            },
            "disclaimer": result["disclaimer"]
        }

        # Persist exactly what the user is shown, so it can be exported later
        record_id, content_hash = save_options_brief(
            ticker, result, raw, response=response, action=action,
            analysis_id=results.get("analysis_id"))
        response["record"] = {"kind": "options", "id": record_id, "hash": content_hash}
        return jsonify(response)

    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        logger.error(f"API error: {e}")
        return jsonify({"success": False, "error": "Options analysis failed. Please try again."}), 500


@app.route("/history", methods=["GET"])
@requires_auth
def history():
    try:
        from database.db import get_recent_analyses, get_recent_options_briefs

        ticker = request.args.get("ticker", None)
        analyses = get_recent_analyses(ticker=ticker, limit=10)
        options = get_recent_options_briefs(ticker=ticker, limit=10)

        return jsonify({
            "success": True,
            "analyses": [
                {
                    "id": r[0],
                    "ticker": r[1],
                    "timestamp": r[2],
                    "sentiment": r[3],
                    "technical": r[4],
                    "risk": r[5]
                } for r in analyses
            ],
            "options_briefs": [
                {
                    "id": r[0],
                    "ticker": r[1],
                    "timestamp": r[2],
                    "strike": r[3],
                    "direction": r[4],
                    "historical_probability": r[5],
                    "edge_rating": r[6],
                    "signal_score": r[7]
                } for r in options
            ]
        })

    except Exception as e:
        logger.error(f"History API error: {e}")
        return jsonify({"success": False, "error": "Failed to fetch history"}), 500


def _clean_field(value, limit=120):
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


@app.route("/export/<kind>/<int:record_id>", methods=["POST"])
@requires_auth
def export_pdf(kind, record_id):
    """
    Renders a stored record as a PDF for the client file.
    The PDF is built only from the database snapshot, never from client-supplied content.
    """
    if kind not in ("analysis", "options"):
        return jsonify({"success": False, "error": "Unknown record type"}), 404

    try:
        body = request.get_json(silent=True) or {}
        client_ref = _clean_field(body.get("client_ref"))
        advisor = _clean_field(body.get("advisor"))

        record = get_record(kind, record_id)
        if not record or not record["response"]:
            return jsonify({"success": False, "error": "Record not found or not exportable"}), 404

        if canonical_hash(record["response"]) != record["stored_hash"]:
            logger.error(f"Integrity check failed: {kind} #{record_id} does not match its stored hash")
            return jsonify({"success": False, "error": "Stored record failed integrity check"}), 409

        from utils.pdf_export import render_pdf

        exported_by = request.authorization.username if request.authorization else "local"
        exported_at = datetime.now()
        pdf = render_pdf(kind, record, client_ref=client_ref, advisor=advisor,
                         exported_by=exported_by, exported_at=exported_at)
        log_export(kind, record_id, exported_by, client_ref, advisor,
                   hashlib.sha256(pdf).hexdigest())

        ticker = re.sub(r"[^A-Z0-9.\-]", "", (record["ticker"] or "").upper())
        stamp = (record["timestamp"] or "")[:16].replace("-", "").replace("T", "-").replace(":", "")
        filename = f"Scorpius_{ticker}_{kind}_{stamp}_{record_id}.pdf"
        return Response(pdf, mimetype="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})

    except Exception as e:
        logger.error(f"Export error for {kind} #{record_id}: {e}")
        return jsonify({"success": False, "error": "PDF export failed"}), 500


if __name__ == "__main__":
    print("\n" + "="*50)
    print("  Scorpius AI — Financial Research API")
    print("  Running on http://localhost:5000")
    print("="*50 + "\n")
    app.run(host="0.0.0.0", debug=False, port=5000)