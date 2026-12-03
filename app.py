"""NetPulse web server.  Start with:  python app.py   then open http://localhost:8000"""
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

import agent
import database
import diagnostics
import sim

app = FastAPI(title="NetPulse", description="AI network troubleshooting agent for small businesses")
database.init_db()
STATIC = Path(__file__).parent / "static"


class ScanRequest(BaseModel):
    fault: str = "none"


class SimRequest(BaseModel):
    scenario: str = "cafe"
    fault: Optional[str] = None


class DiagnoseRequest(BaseModel):
    scan_id: int
    question: Optional[str] = None


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/faults")
def faults():
    return diagnostics.SIMULATED_FAULTS


@app.post("/api/scan")
def scan(req: ScanRequest):
    results = diagnostics.run_full_scan(req.fault)
    scan_id = database.save_scan(results)
    return database.get_scan(scan_id)


@app.post("/api/diagnose")
def diagnose(req: DiagnoseRequest):
    scan = database.get_scan(req.scan_id)
    if not scan:
        raise HTTPException(404, "scan not found")
    result = agent.diagnose(scan, req.question)
    database.save_diagnosis(req.scan_id, req.question, result["answer"], result["tools_used"], result["engine"])
    return result


@app.get("/api/history")
def history():
    return database.list_scans()


@app.get("/api/scan/{scan_id}")
def get_scan(scan_id: int):
    s = database.get_scan(scan_id)
    if not s:
        raise HTTPException(404, "scan not found")
    return s


@app.get("/api/sim/scenarios")
def sim_scenarios():
    return sim.list_scenarios()


@app.post("/api/sim/run")
def sim_run(req: SimRequest):
    result = sim.run_simulation(req.scenario, req.fault)
    result["id"] = database.save_simulation(result)
    return result


@app.get("/api/sim/history")
def sim_history():
    return {"runs": database.list_simulations(), "stats": database.sim_stats()}


if __name__ == "__main__":
    import uvicorn
    print("\n  NetPulse running at  http://localhost:8000\n")
    uvicorn.run(app, host="127.0.0.1", port=8000)
