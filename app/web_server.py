"""Zero-dependency HTTP + REST API Demo Web Server for GridReserve Agent."""

from __future__ import annotations

import json
import mimetypes
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agent.planner import GridReserveAgent
from src.analytics.attribution import attribute_low_reserve, detect_low_reserve_days

WEB_DIR = PROJECT_ROOT / "web"
RESULTS_DIR = PROJECT_ROOT / "experiments" / "results"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

_AGENT_SINGLETON: GridReserveAgent | None = None


def get_agent() -> GridReserveAgent:
    global _AGENT_SINGLETON
    if _AGENT_SINGLETON is None:
        _AGENT_SINGLETON = GridReserveAgent()
    return _AGENT_SINGLETON


class GridReserveHTTPHandler(BaseHTTPRequestHandler):
    """Serves static web/ assets plus live Agent & Scenario API endpoints."""

    server_version = "GridReserveHTTP/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        # Clean concise server log
        sys.stdout.write(f"[GridReserveWeb] {self.address_string()} - {format % args}\n")
        sys.stdout.flush()

    def _send_json(self, payload: Any, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(raw)

    def _serve_static(self, rel_path: str) -> None:
        clean_rel = rel_path.lstrip("/") or "index.html"
        target = (WEB_DIR / clean_rel).resolve()
        if not str(target).startswith(str(WEB_DIR.resolve())) or not target.is_file():
            self._send_json({"error": "Not found", "path": rel_path}, status=404)
            return

        mime, _ = mimetypes.guess_type(str(target))
        if target.suffix == ".js":
            mime = "application/javascript; charset=utf-8"
        elif target.suffix == ".css":
            mime = "text/css; charset=utf-8"
        elif target.suffix == ".html":
            mime = "text/html; charset=utf-8"
        elif not mime:
            mime = "application/octet-stream"

        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/api/health":
            agent = get_agent()
            self._send_json(
                {
                    "status": "ok",
                    "service": "GridReserve Agent Demo API",
                    "merged_days": int(len(agent.df_grid)),
                    "kb_units": int(len(agent.unit_kb.df)),
                }
            )
            return

        if path == "/api/attribution":
            target_date = qs.get("date", ["2025-09-23"])[0]
            try:
                diag = attribute_low_reserve(target_date, top_k=8)
                self._send_json({"status": "ok", "diagnosis": diag})
            except ValueError as exc:
                self._send_json({"status": "error", "error": str(exc)}, status=400)
            return

        if path == "/api/low_reserve_days":
            self._send_json({"days": detect_low_reserve_days(10.0)})
            return

        if path == "/api/experiments":
            out = {}
            for key, fname in [
                ("e1", "e1_load_forecast.json"),
                ("e2", "e2_incident_backtest.json"),
                ("e3", "e3_agent_eval.json"),
                ("e4", "e4_light_rules.json"),
            ]:
                fp = RESULTS_DIR / fname
                if fp.exists():
                    out[key] = json.loads(fp.read_text(encoding="utf-8"))
            self._send_json(out)
            return

        if path == "/api/summary":
            report_path = PROCESSED_DIR / "cleaning_report.json"
            report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
            self._send_json({"cleaning_report": report, "kb_summary": get_agent().unit_kb.summary()})
            return

        self._serve_static(path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        length = int(self.headers.get("Content-Length", "0"))
        body_raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(body_raw.decode("utf-8"))
        except Exception:
            self._send_json({"error": "Invalid JSON body"}, status=400)
            return

        agent = get_agent()

        if path == "/api/query":
            query = str(body.get("query", "")).strip()
            params = body.get("params")
            if not query:
                self._send_json({"error": "Missing 'query' field"}, status=400)
                return
            res = agent.run(query, params=params)
            self._send_json(res)
            return

        if path == "/api/scenario":
            target_date = str(body.get("date", "2025-09-18"))
            outage_units = list(body.get("outage_units", []))
            load_delta_pct = float(body.get("load_delta_pct", 0.0))
            temp_delta_c = float(body.get("temp_delta_c", 0.0))
            extra_outage = float(body.get("extra_outage_wan_kw", 0.0))
            supply_mode = str(
                body.get("supply_mode", "pre_incident_weekday_median" if target_date <= "2026-08-31" else "auto")
            )
            try:
                sc = agent.scenario_engine.run_scenario(
                    target_date=target_date,
                    outage_units=outage_units,
                    load_delta_pct=load_delta_pct,
                    temp_delta_c=temp_delta_c,
                    supply_mode=supply_mode,
                    extra_outage_wan_kw=extra_outage,
                )
                self._send_json({"status": "ok", "scenario": sc})
            except ValueError as exc:
                self._send_json({"status": "error", "error": str(exc)}, status=400)
            return

        self._send_json({"error": "Endpoint not found"}, status=404)


def run_server(host: str = "127.0.0.1", port: int = 8080) -> None:
    print(f"Initializing GridReserve Agent engine...")
    get_agent()
    server = ThreadingHTTPServer((host, port), GridReserveHTTPHandler)
    print(f"GridReserve Demo Website & API running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
        server.server_close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="GridReserve Agent Demo Website Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    run_server(host=args.host, port=args.port)
