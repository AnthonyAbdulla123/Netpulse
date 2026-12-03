# NetPulse – AI Network Troubleshooting Agent

NetPulse scans a small business network (router, internet, DNS, web access,
business services, devices on the LAN), saves each scan in a database, and uses
an AI agent with tool calling to explain problems in plain English and give
step-by-step fixes.

**Author:** Anthony Abdulla · CIT Capstone, Fall 2026

---

## 1. Setup (one time, ~10 minutes)

1. Install **Python 3.10 or newer** from https://www.python.org/downloads/
   - Windows: on the first installer screen, tick **"Add python.exe to PATH"**.
2. Unzip this folder somewhere easy, like your Desktop.

## 2. Run it

**Windows:** double-click `start.bat`
**Mac/Linux:** open Terminal in this folder and run `bash start.sh`

The first run installs everything, which takes a minute. Then open
**http://localhost:8000** in your browser. Press `Ctrl + C` in the window to stop it.

Manual way (any OS):
```
python -m venv venv
venv\Scripts\activate        (Windows)   |   source venv/bin/activate   (Mac/Linux)
pip install -r requirements.txt
python app.py
```

## 3. Turn on the real AI agent (optional but recommended)

Without a key, NetPulse uses its built-in rules engine ("offline mode"), so the
demo always works. To use the real AI agent with tool calling:

1. Create a key at https://console.anthropic.com (add a few dollars of credit).
2. Set it before starting:
   - Windows (Command Prompt): `set ANTHROPIC_API_KEY=sk-ant-...` then `python app.py`
   - Mac/Linux: `export ANTHROPIC_API_KEY=sk-ant-...` then `python app.py`

   Or paste the key into `start.bat` / `start.sh` where it says `PASTE_KEY_HERE`.

The bottom of the agent panel shows which engine answered. If the key fails,
NetPulse falls back to offline mode automatically.

Optional: change the model with `NETPULSE_MODEL` (default `claude-sonnet-5-5`).

## 4. Demo script (3–4 minutes)

NetPulse opens on the **Simulation Lab**: a live, animated map of a small
business network (internet, ISP modem, router/firewall, DNS, Microsoft 365,
card processor and office devices). The cyan dots are data flowing.

1. **Problem (30s):** "Small businesses don't have IT staff. When something
   breaks, the owner can't tell if it's the router, the provider, or DNS."
2. **Story scenario (60s):** click **Bean There Café** and read the owner's
   complaint. Press **Run Agent**. Watch the agent work from the inside out:
   the purple probe travels across the map, each part it tests turns
   green or red, and the console shows every tool call. It finishes by
   flagging the **ROOT CAUSE** (DNS server) and explaining the fix in plain English.
3. **Fix it (15s):** press **Apply Fix**. The network heals and traffic flows again.
4. **Break-It Mode (60s), the crowd-pleaser:** click **💥 Break-It Mode**, ask a
   classmate or professor to pick any pink part of the network, click it, and
   press **Run Agent**. The agent only knows "something's not working" and
   has to find what they broke.
5. **Mystery Problem (optional):** a random fault that even you don't know.
6. **Real network (45s):** switch to **📡 Live Scan** and run a real scan of
   the room's network to show it isn't only a simulation.
7. **Database (15s):** point at **Agent Record**. Every run is saved, with a
   root-cause success rate and the average number of tests per diagnosis.
8. **Next steps:** Azure hosting, scheduled scans, email/SMS alerts, multi-site.

### Simulation scenarios
| Business | Complaint | Real cause the agent must find |
|---|---|---|
| ☕ Bean There Café | Card reader "Network Error" | ISP DNS server down |
| 🦷 Smile Bright Dental | Nothing works, but printer prints | Router frozen |
| 🥐 Main Street Bakery | Internet down, already restarted router | ISP outage beyond the modem |
| ⚖️ Rivera Law Office | Web works, Outlook won't send | Firewall blocking port 587 |
| 🖨️ Paterson Print Shop | Everything painfully slow | PC uploading a 48 GB backup |
| 🏋️ Iron Gym | Unknown device on Wi-Fi | Rogue device with Telnet open (security) |

**How the simulation works:** `sim.py` models the network as a virtual
network. Each scenario plants one fault. The agent gets **only** the owner's
complaint and the device inventory, never the answer, and must call tools
(ping, DNS lookup, port check, traceroute, bandwidth per device, device list)
until the evidence points to the root cause. With an API key the real AI
model chooses every tool call, and its reasoning appears in purple in the
console. Without a key a built-in expert playbook runs the same investigation.

## 5. How it works

```
Browser dashboard (static/index.html)
        │  REST API (JSON)
        ▼
FastAPI server (app.py)
   ├── diagnostics.py  → ping, gateway, DNS, HTTP, port checks, ARP device list
   ├── agent.py        → LLM agent loop with 5 tools (ping_host, dns_lookup,
   │                     check_port, http_check, list_lan_devices)
   │                     + rule-based fallback engine
   ├── sim.py          → Simulation Lab: virtual network, 6 faults, 7 tools,
   │                     AI agent loop + offline playbook
   └── database.py     → SQLite: scans, diagnoses, simulations tables
```

**Agent loop:** the scan results go to the LLM with tool definitions. The model
decides which tools to call, NetPulse runs them on the real network and returns
the output, and this repeats (up to 6 steps) until the model writes a
plain-English diagnosis. Every tool call is saved and shown in the UI.

**Demo mode** injects a fault into the scan and into the agent's tool results,
so the diagnosis stays consistent even when the real network is healthy.

| API endpoint | Purpose |
|---|---|
| `POST /api/scan` | Run a scan (`{"fault": "none"|"dns"|"gateway"|"slow"|"port"}`) |
| `POST /api/diagnose` | Agent diagnosis (`{"scan_id": 1, "question": "..."}`) |
| `GET /api/history` | Recent scans |
| `GET /api/scan/{id}` | One saved scan |
| `GET /api/sim/scenarios` | Simulation scenarios and breakable parts |
| `POST /api/sim/run` | Run the agent on a scenario (`{"scenario": "cafe"}` or `{"scenario": "custom", "fault": "dns"}`) |
| `GET /api/sim/history` | Saved simulation runs and success stats |
| `GET /docs` | Auto-generated API docs (good to show!) |

## 6. Known limitations / future work
- Scans the network of the computer it runs on (no remote agents yet)
- SQLite for the demo; the schema maps to PostgreSQL for the Azure deployment
- Some corporate or school networks block ping, so NetPulse falls back to TCP timing
- Planned: scheduled scans, email/SMS alerts, multi-site dashboard, Azure hosting
