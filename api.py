from flask import Flask, request, jsonify
from flask_cors import CORS
from database.db import initialize_db, save_options_brief
from utils.input_validator import validate_ticker
from utils.logger import get_logger

import os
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

        return jsonify({
            "success": True,
            "ticker": ticker,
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
        })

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
        save_options_brief(ticker, result, raw)

        return jsonify({
            "success": True,
            "ticker": ticker,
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
        })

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
                    "ticker": r[0],
                    "timestamp": r[1],
                    "sentiment": r[2],
                    "technical": r[3],
                    "risk": r[4]
                } for r in analyses
            ],
            "options_briefs": [
                {
                    "ticker": r[0],
                    "timestamp": r[1],
                    "strike": r[2],
                    "direction": r[3],
                    "historical_probability": r[4],
                    "edge_rating": r[5],
                    "signal_score": r[6]
                } for r in options
            ]
        })

    except Exception as e:
        logger.error(f"History API error: {e}")
        return jsonify({"success": False, "error": "Failed to fetch history"}), 500


if __name__ == "__main__":
    print("\n" + "="*50)
    print("  Scorpius AI — Financial Research API")
    print("  Running on http://localhost:5000")
    print("="*50 + "\n")
    app.run(host="0.0.0.0", debug=False, port=5000)