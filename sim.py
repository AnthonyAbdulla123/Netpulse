"""NetPulse Simulation Lab.

A virtual small-business network the agent can troubleshoot. Each scenario
injects one fault. The agent only sees the owner's complaint and the device
inventory; it has to find the fault by calling tools, just like on a real
network. Tool results come from this virtual network instead of real packets.
"""
from __future__ import annotations

import json
import os
import random
import time

# ------------------------------------------------------------------ the network
NODES = {
    "internet": {"name": "Internet", "ip": "8.8.8.8", "kind": "cloud"},
    "dns":      {"name": "DNS Server (ISP)", "ip": "75.75.75.75", "kind": "server"},
    "m365":     {"name": "Microsoft 365", "ip": "52.96.0.10", "kind": "cloud", "hosts": ["outlook.office365.com", "smtp.office365.com"]},
    "payments": {"name": "Card Processor", "ip": "34.120.8.44", "kind": "cloud", "hosts": ["api.cardprocessor.net"]},
    "isp":      {"name": "ISP Modem", "ip": "192.168.100.1", "kind": "modem"},
    "router":   {"name": "Router / Firewall", "ip": "192.168.1.1", "kind": "router"},
    "pc":       {"name": "Office PC", "ip": "192.168.1.10", "kind": "device", "mac": "3c-52-82-1a-44-01", "vendor": "Dell"},
    "laptop":   {"name": "Owner Laptop (NetPulse)", "ip": "192.168.1.23", "kind": "device", "mac": "f4-8c-50-aa-12-23", "vendor": "Alienware"},
    "pos":      {"name": "Card Reader", "ip": "192.168.1.20", "kind": "device", "mac": "00-1b-b5-77-30-20", "vendor": "Verifone"},
    "printer":  {"name": "Printer", "ip": "192.168.1.30", "kind": "device", "mac": "a0-b3-cc-10-9e-30", "vendor": "HP"},
    "phone":    {"name": "Staff Phone", "ip": "192.168.1.41", "kind": "device", "mac": "8a-1e-ff-02-c1-41", "vendor": "Apple"},
    "rogue":    {"name": "Unknown Device", "ip": "192.168.1.66", "kind": "device", "mac": "24-6f-28-de-ad-66", "vendor": "Espressif (unknown)"},
}
LAN = {"router", "pc", "laptop", "pos", "printer", "phone", "rogue"}
WAN = {"internet", "dns", "m365", "payments"}
COMMON_DOMAINS = {"google.com": "142.250.80.46", "microsoft.com": "20.70.246.20", "wpunj.edu": "104.18.20.33"}

FAULTS = {
    "dns":       {"label": "DNS server down",            "root": "dns"},
    "router":    {"label": "Router frozen",              "root": "router"},
    "isp":       {"label": "Internet provider outage",   "root": "isp"},
    "smtp":      {"label": "Email port blocked",         "root": "router"},
    "bandwidth": {"label": "Bandwidth hog",              "root": "pc"},
    "rogue":     {"label": "Unknown device on network",  "root": "rogue"},
}
# what clicking a part of the map breaks in Break-it mode
BREAKABLE = {"dns": "dns", "router": "router", "isp": "isp", "m365": "smtp", "pc": "bandwidth", "rogue": "rogue"}

SCENARIOS = {
    "cafe":   {"business": "Bean There Café", "icon": "☕", "fault": "dns",
               "complaint": "Our card reader says 'Network Error' on every sale. The Wi-Fi shows connected with full bars!"},
    "dental": {"business": "Smile Bright Dental", "icon": "🦷", "fault": "router",
               "complaint": "Nothing works. No internet on any computer, but weirdly the printer still prints."},
    "bakery": {"business": "Main Street Bakery", "icon": "🥐", "fault": "isp",
               "complaint": "Internet's been down since 9am. The router lights look normal and we already restarted it twice."},
    "law":    {"business": "Rivera Law Office", "icon": "⚖️", "fault": "smtp",
               "complaint": "We can browse websites fine, but Outlook won't send emails. They just sit in the Outbox."},
    "print":  {"business": "Paterson Print Shop", "icon": "🖨️", "fault": "bandwidth",
               "complaint": "Everything is painfully slow today. Video calls keep freezing and pages take forever."},
    "gym":    {"business": "Iron Gym", "icon": "🏋️", "fault": "rogue",
               "complaint": "The Wi-Fi feels off lately, and I noticed a device name on the network I don't recognize."},
}


def _node_for(host: str) -> str | None:
    host = (host or "").lower().replace("https://", "").replace("http://", "").split("/")[0]
    for nid, n in NODES.items():
        if host == n["ip"] or host in n.get("hosts", []):
            return nid
    if host in COMMON_DOMAINS or host.endswith(".com") or host.endswith(".edu") or host.endswith(".net"):
        return "internet"
    return None


# ------------------------------------------------------------------ virtual tools
class VirtualNetwork:
    def __init__(self, fault: str):
        self.fault = fault

    # -- helpers
    def _resolves(self) -> bool:
        return self.fault not in ("dns", "router", "isp")

    def _reachable(self, nid: str) -> bool:
        f = self.fault
        if nid in LAN:
            return not (f == "router" and nid == "router")
        if nid == "isp":
            return f != "router"
        # WAN
        if f in ("router", "isp"):
            return False
        if f == "dns" and nid == "dns":
            return False
        return True

    def _latency(self, nid: str) -> tuple[float, float]:
        base = {"router": 2, "isp": 4, "internet": 18, "dns": 15, "m365": 22, "payments": 25}.get(nid, 3)
        if self.fault == "bandwidth" and nid not in LAN:
            return 480.0 + random.randint(-40, 40), 30.0
        if self.fault == "bandwidth" and nid == "pc":
            return 45.0, 0.0
        return float(base + random.randint(0, 3)), 0.0

    # -- tools
    def ping_host(self, host: str) -> dict:
        nid = _node_for(host)
        if nid is None and not host.replace(".", "").isdigit():
            return {"host": host, "reachable": False, "error": "unknown host"}
        if nid is None:
            return {"host": host, "reachable": False, "packet_loss_pct": 100.0}
        if not host.replace(".", "").isdigit() and not self._resolves():
            return {"host": host, "reachable": False, "error": f"could not resolve {host}"}
        if not self._reachable(nid):
            return {"host": host, "reachable": False, "packet_loss_pct": 100.0, "avg_latency_ms": None}
        lat, loss = self._latency(nid)
        return {"host": host, "reachable": True, "packet_loss_pct": loss, "avg_latency_ms": lat}

    def dns_lookup(self, domain: str) -> dict:
        if not self._resolves():
            return {"domain": domain, "resolved": False, "error": "DNS request timed out (server 75.75.75.75)", "time_ms": 5000.0}
        nid = _node_for(domain)
        ip = COMMON_DOMAINS.get(domain) or (NODES[nid]["ip"] if nid else "93.184.215.14")
        return {"domain": domain, "resolved": True, "addresses": [ip], "time_ms": 900.0 if self.fault == "bandwidth" else 21.0}

    def check_port(self, host: str, port: int) -> dict:
        port = int(port)
        nid = _node_for(host)
        if not host.replace(".", "").isdigit() and not self._resolves():
            return {"host": host, "port": port, "open": False, "error": "name resolution failed"}
        if nid is None or not self._reachable(nid):
            return {"host": host, "port": port, "open": False, "error": "host unreachable"}
        if self.fault == "smtp" and port in (25, 465, 587):
            return {"host": host, "port": port, "open": False, "error": "connection reset by 192.168.1.1 (firewall rule)"}
        if nid == "rogue":
            return {"host": host, "port": port, "open": port in (23, 80), "service": {23: "telnet", 80: "http"}.get(port)}
        open_ports = {"m365": {443, 587, 993}, "payments": {443}, "internet": {80, 443, 53}, "dns": {53},
                      "router": {53, 80, 443}, "printer": {9100, 80}, "pos": {443}}
        return {"host": host, "port": port, "open": port in open_ports.get(nid, {443}), "connect_ms": self._latency(nid)[0]}

    def http_check(self, url: str = "https://www.google.com") -> dict:
        if not self._resolves():
            return {"url": url, "ok": False, "error": "could not resolve host"}
        nid = _node_for(url) or "internet"
        if not self._reachable(nid):
            return {"url": url, "ok": False, "error": "connection timed out"}
        return {"url": url, "ok": True, "status_code": 200, "time_ms": 6800.0 if self.fault == "bandwidth" else 180.0}

    def list_lan_devices(self) -> dict:
        ids = ["router", "pc", "laptop", "pos", "printer", "phone"] + (["rogue"] if self.fault == "rogue" else [])
        devs = []
        for i in ids:
            n = NODES[i]
            if i == "router" and self.fault == "router":
                continue
            devs.append({"ip": n["ip"], "mac": n.get("mac", "c0-ff-ee-00-00-01"),
                         "vendor": n.get("vendor", "Netgear"), "hostname": "?" if i == "rogue" else n["name"]})
        return {"devices": devs, "known_inventory": [NODES[i]["name"] for i in ids if i != "rogue"]}

    def traceroute(self, host: str) -> dict:
        nid = _node_for(host) or "internet"
        dest = NODES[nid]["ip"]
        hops = []
        if self.fault == "router":
            return {"host": host, "hops": [{"hop": 1, "ip": "*", "ms": None}], "completed": False}
        hops.append({"hop": 1, "ip": "192.168.1.1", "ms": 2.0})
        hops.append({"hop": 2, "ip": "192.168.100.1", "ms": 400.0 if self.fault == "bandwidth" else 4.0})
        if nid in LAN or nid == "isp":
            return {"host": host, "hops": hops[: 1 if nid in LAN else 2], "completed": True}
        if self.fault == "isp":
            hops += [{"hop": 3, "ip": "*", "ms": None}, {"hop": 4, "ip": "*", "ms": None}]
            return {"host": host, "hops": hops, "completed": False}
        hops.append({"hop": 3, "ip": "68.86.90.1", "ms": 430.0 if self.fault == "bandwidth" else 11.0})
        if not self._reachable(nid):
            hops.append({"hop": 4, "ip": "*", "ms": None})
            return {"host": host, "hops": hops, "completed": False}
        hops.append({"hop": 4, "ip": dest, "ms": self._latency(nid)[0]})
        return {"host": host, "hops": hops, "completed": True}

    def bandwidth_by_device(self) -> dict:
        if self.fault == "bandwidth":
            usage = [{"device": "Office PC (192.168.1.10)", "upload_pct": 92, "activity": "Cloud backup uploading 48 GB"},
                     {"device": "Staff Phone (192.168.1.41)", "upload_pct": 3, "activity": "Video streaming"},
                     {"device": "Owner Laptop (192.168.1.23)", "upload_pct": 2, "activity": "Web browsing"}]
        else:
            usage = [{"device": "Owner Laptop (192.168.1.23)", "upload_pct": 6, "activity": "Web browsing"},
                     {"device": "Staff Phone (192.168.1.41)", "upload_pct": 4, "activity": "Music streaming"},
                     {"device": "Office PC (192.168.1.10)", "upload_pct": 3, "activity": "Email"}]
        if self.fault == "rogue":
            usage.append({"device": "Unknown (192.168.1.66)", "upload_pct": 9, "activity": "Constant small uploads to 185.220.101.4"})
        return {"link_capacity_mbps": 100, "devices": usage}

    def run(self, name: str, args: dict) -> dict:
        fn = getattr(self, name, None)
        if not fn or name.startswith("_") or name == "run":
            return {"error": f"unknown tool {name}"}
        return fn(**args)


# ------------------------------------------------------------------ step presentation
def _step(name: str, args: dict, out: dict) -> dict:
    """Attach the map node to highlight, a pass/fail status and a one-line summary."""
    host = args.get("host") or args.get("domain") or args.get("url") or ""
    node = _node_for(host)
    if name == "dns_lookup":
        node = "dns"
    if name in ("list_lan_devices", "bandwidth_by_device"):
        node = "router"
    status, summary = "ok", ""
    if name == "ping_host":
        if out.get("reachable"):
            lat, loss = out.get("avg_latency_ms"), out.get("packet_loss_pct") or 0
            status = "warn" if loss or (lat or 0) > 150 else "ok"
            summary = f"{host} replied in {lat:.0f} ms, {loss:.0f}% loss"
        else:
            status, summary = "fail", f"{host} did not respond ({out.get('error', '100% packet loss')})"
    elif name == "dns_lookup":
        if out.get("resolved"):
            status = "warn" if out["time_ms"] > 300 else "ok"
            summary = f"{host} → {out['addresses'][0]} in {out['time_ms']:.0f} ms"
        else:
            status, summary = "fail", f"Could not resolve {host}: {out.get('error')}"
    elif name == "check_port":
        p = args.get("port")
        if out.get("open"):
            status = "warn" if node == "rogue" else "ok"
            summary = f"Port {p} OPEN on {host}" + (f" ({out['service']})" if out.get("service") else "")
        else:
            status = "fail" if node != "rogue" else "ok"
            summary = f"Port {p} closed on {host}" + (f": {out['error']}" if out.get("error") else "")
            if "firewall" in out.get("error", ""):
                node = "router"
    elif name == "http_check":
        if out.get("ok"):
            status = "warn" if out["time_ms"] > 2000 else "ok"
            summary = f"Web page loaded in {out['time_ms']:.0f} ms"
        else:
            status, summary = "fail", f"Web page failed: {out.get('error')}"
    elif name == "list_lan_devices":
        unknown = [d for d in out["devices"] if d["hostname"] == "?"]
        status = "warn" if unknown else "ok"
        summary = f"{len(out['devices'])} devices found" + (f", 1 UNKNOWN: {unknown[0]['ip']} ({unknown[0]['vendor']})" if unknown else ", all recognized")
        if unknown:
            node = "rogue"
    elif name == "traceroute":
        last = out["hops"][-1]
        if out["completed"]:
            slow = max((h["ms"] or 0) for h in out["hops"]) > 150
            status = "warn" if slow else "ok"
            summary = f"Route to {host} completed in {len(out['hops'])} hops" + (" (slow at hop 2)" if slow else "")
        else:
            good = [h for h in out["hops"] if h["ip"] != "*"]
            status = "fail"
            summary = (f"Route to {host} dies after hop {len(good)} ({good[-1]['ip']})" if good
                       else f"Route to {host} fails at hop 1: the router never answered")
            node = {0: "router", 1: "isp", 2: "isp"}.get(len(good), node)
    elif name == "bandwidth_by_device":
        top = max(out["devices"], key=lambda d: d["upload_pct"])
        status = "fail" if top["upload_pct"] > 50 else "ok"
        summary = f"Top user: {top['device']} at {top['upload_pct']}% ({top['activity']})"
        if top["upload_pct"] > 50:
            node = "pc"
        odd = [d for d in out["devices"] if d["device"].startswith("Unknown")]
        if odd:
            status, node = "warn", "rogue"
            summary = f"Unknown device is uploading constantly: {odd[0]['activity']}"
    return {"tool": name, "input": args, "output": out, "node": node or "internet", "status": status, "summary": summary}


# ------------------------------------------------------------------ agents
SIM_TOOLS_EXTRA = [
    {"name": "traceroute", "description": "Trace the network path (hops) to a host to see where traffic stops.",
     "input_schema": {"type": "object", "properties": {"host": {"type": "string"}}, "required": ["host"]}},
    {"name": "bandwidth_by_device", "description": "Show how much of the internet connection each device is using right now.",
     "input_schema": {"type": "object", "properties": {}}},
]

SIM_SYSTEM = """You are NetPulse, an AI network troubleshooting agent for small businesses.
A business owner reported a problem. Investigate the network with your tools until you find the ROOT CAUSE.
Think like a network technician: work from the local network outward (router -> ISP modem -> internet -> DNS -> services).
Call one tool at a time. Do not guess; confirm with evidence. Use at most 7 tool calls.

Network inventory:
- Router/Firewall 192.168.1.1, ISP modem 192.168.100.1, ISP DNS server 75.75.75.75
- Office PC 192.168.1.10, Owner Laptop 192.168.1.23 (NetPulse runs here), Card Reader 192.168.1.20,
  Printer 192.168.1.30, Staff Phone 192.168.1.41
- Cloud services: smtp.office365.com / outlook.office365.com (email), api.cardprocessor.net (payments)

When done, answer with these headings:
**What's wrong** (1-2 sentences for the owner), **Root cause** (technical, cite the evidence),
**How to fix it** (numbered steps), **When to call a professional**."""

SCRIPTS = {
    "dns": [("ping_host", {"host": "192.168.1.1"}), ("ping_host", {"host": "8.8.8.8"}),
            ("dns_lookup", {"domain": "api.cardprocessor.net"}), ("dns_lookup", {"domain": "google.com"}),
            ("ping_host", {"host": "75.75.75.75"})],
    "router": [("ping_host", {"host": "192.168.1.1"}), ("ping_host", {"host": "192.168.1.30"}),
               ("traceroute", {"host": "8.8.8.8"})],
    "isp": [("ping_host", {"host": "192.168.1.1"}), ("ping_host", {"host": "192.168.100.1"}),
            ("ping_host", {"host": "8.8.8.8"}), ("traceroute", {"host": "8.8.8.8"})],
    "smtp": [("http_check", {"url": "https://www.google.com"}), ("dns_lookup", {"domain": "smtp.office365.com"}),
             ("check_port", {"host": "outlook.office365.com", "port": 443}), ("check_port", {"host": "smtp.office365.com", "port": 587})],
    "bandwidth": [("ping_host", {"host": "192.168.1.1"}), ("ping_host", {"host": "8.8.8.8"}),
                  ("traceroute", {"host": "8.8.8.8"}), ("bandwidth_by_device", {})],
    "rogue": [("list_lan_devices", {}), ("check_port", {"host": "192.168.1.66", "port": 23}),
              ("bandwidth_by_device", {})],
}

DIAGNOSES = {
    "dns": """**What's wrong**
Devices are connected to the internet, but they can't look up website names, so the card reader can't find the payment server.

**Root cause**
The ISP's DNS server (75.75.75.75) is down. The router and 8.8.8.8 both respond, so the connection works, but every name lookup times out and the DNS server doesn't answer pings.

**How to fix it**
1. Log in to the router (192.168.1.1) and open the DNS settings.
2. Change the DNS servers to 1.1.1.1 and 8.8.8.8.
3. Restart the card reader and run a test sale.

**When to call a professional**
If lookups still fail after changing DNS, or the card reader has its own locked network settings.""",
    "router": """**What's wrong**
The router has frozen, so no device can reach the internet. Devices can still talk to each other locally, which is why the printer still works.

**Root cause**
The router (192.168.1.1) doesn't respond to pings and the traceroute fails at hop 1, but the printer (192.168.1.30) replies, so the local network itself is fine.

**How to fix it**
1. Unplug the router's power for 30 seconds.
2. Plug it back in and wait 2 minutes for the lights to settle.
3. Run NetPulse again to confirm.
4. If it freezes often, update its firmware or replace it.

**When to call a professional**
If the router won't come back after a restart, or freezes more than once a week.""",
    "isp": """**What's wrong**
Everything inside the bakery is working. The outage is with the internet provider, which is why restarting the router didn't help.

**Root cause**
The router (192.168.1.1) and ISP modem (192.168.100.1) both respond, but the traceroute to 8.8.8.8 dies right after the modem. Traffic leaves the building and stops inside the provider's network.

**How to fix it**
1. Call your internet provider and report an outage. Mention that the traceroute stops after the modem.
2. Check the provider's outage map or app.
3. For card payments, switch the card reader to cellular backup or a phone hotspot in the meantime.

**When to call a professional**
Now. This has to be fixed by the provider, not on site.""",
    "smtp": """**What's wrong**
The internet and Microsoft 365 work, but the firewall is blocking the port Outlook uses to send email.

**Root cause**
Web pages load and port 443 to Microsoft 365 is open, but port 587 (SMTP submission) is reset by the router at 192.168.1.1. A firewall rule is blocking outgoing email.

**How to fix it**
1. Log in to the router's firewall settings.
2. Find the outbound rule blocking ports 25/587 and allow TCP 587 to smtp.office365.com.
3. Save, then send a test email from Outlook.

**When to call a professional**
If the firewall is managed by an outside IT company or is a business-grade appliance.""",
    "bandwidth": """**What's wrong**
One computer is using almost the whole internet connection, so everything else is slow.

**Root cause**
The local network is fast (2 ms to the router), but internet latency is about 480 ms with 30% packet loss and the delay starts at hop 2, which is upload congestion. The Office PC is using 92% of the upload running a 48 GB cloud backup.

**How to fix it**
1. Pause the cloud backup on the Office PC.
2. Schedule backups for after business hours.
3. Turn on QoS in the router to give video calls priority.

**When to call a professional**
If the business regularly needs more bandwidth than the current internet plan provides.""",
    "rogue": """**What's wrong**
An unrecognized device is connected to your network and behaving suspiciously. Treat it as a security risk.

**Root cause**
A device at 192.168.1.66 (Espressif, a chip used in cheap smart devices) isn't in the inventory, has Telnet (port 23, unencrypted remote access) open, and keeps uploading to an outside address.

**How to fix it**
1. Block the MAC address 24-6f-28-de-ad-66 in the router settings.
2. Change the Wi-Fi password and reconnect only known devices.
3. Set up a separate guest Wi-Fi network for customers.

**When to call a professional**
If you find customer or payment data may have been exposed. Report it to your IT/security provider.""",
}


def _llm_investigate(net: VirtualNetwork, complaint: str) -> tuple[list[dict], str, str]:
    import anthropic
    from agent import MODEL, TOOLS
    client = anthropic.Anthropic()
    messages = [{"role": "user", "content": f"Owner's complaint: \"{complaint}\"\nInvestigate and find the root cause."}]
    steps = []
    for _ in range(9):
        resp = client.messages.create(model=MODEL, max_tokens=1500, system=SIM_SYSTEM,
                                      tools=TOOLS + SIM_TOOLS_EXTRA, messages=messages)
        thinking = "".join(b.text for b in resp.content if b.type == "text").strip()
        if resp.stop_reason != "tool_use":
            return steps, thinking, f"AI agent ({MODEL})"
        messages.append({"role": "assistant", "content": resp.content})
        results = []
        for b in resp.content:
            if b.type == "tool_use":
                out = net.run(b.name, dict(b.input))
                st = _step(b.name, dict(b.input), out)
                if thinking:
                    st["thought"] = thinking[:300]
                    thinking = ""
                steps.append(st)
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": json.dumps(out)})
        messages.append({"role": "user", "content": results})
    return steps, "The agent hit its step limit before finishing.", f"AI agent ({MODEL})"


def run_simulation(scenario: str, fault: str | None = None) -> dict:
    mystery = scenario == "mystery"
    if mystery:
        scenario = random.choice(list(SCENARIOS))
    if scenario == "custom":
        fault = fault if fault in FAULTS else "dns"
        sc = {"business": "Break-It Mode", "icon": "💥", "fault": fault,
              "complaint": "Someone broke part of the network. The owner just says: \"Something's not working right.\""}
    else:
        sc = SCENARIOS.get(scenario) or SCENARIOS["cafe"]
        fault = sc["fault"]

    net = VirtualNetwork(fault)
    start = time.perf_counter()
    engine = "Built-in rules (offline mode)"
    steps, answer = [], ""
    if os.getenv("ANTHROPIC_API_KEY"):
        try:
            steps, answer, engine = _llm_investigate(net, sc["complaint"])
        except Exception as exc:
            engine = f"Built-in rules (AI unavailable: {str(exc)[:60]})"
            steps = []
    if not steps:
        steps = [_step(t, a, net.run(t, a)) for t, a in SCRIPTS[fault]]
        answer = DIAGNOSES[fault]

    return {
        "scenario": scenario, "mystery": mystery, "business": sc["business"], "icon": sc["icon"],
        "complaint": sc["complaint"], "fault": fault, "fault_label": FAULTS[fault]["label"],
        "root_node": FAULTS[fault]["root"], "steps": steps, "answer": answer, "engine": engine,
        "agent_seconds": round(time.perf_counter() - start, 2),
    }


def list_scenarios() -> dict:
    return {"scenarios": [{"id": k, **{x: v[x] for x in ("business", "icon", "complaint")}} for k, v in SCENARIOS.items()],
            "breakable": BREAKABLE, "faults": {k: v["label"] for k, v in FAULTS.items()}}
