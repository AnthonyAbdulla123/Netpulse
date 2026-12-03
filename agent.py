"""NetPulse AI agent.

The agent gets the scan results, can call real diagnostic tools to dig deeper
(tool calling), and answers in plain English for a non-technical owner.

If no ANTHROPIC_API_KEY is set, a rule-based engine produces the diagnosis
instead, so the app always works in a demo.
"""
from __future__ import annotations

import json
import os

import diagnostics as d

MODEL = os.getenv("NETPULSE_MODEL", "claude-sonnet-5-5")
MAX_STEPS = 6

SYSTEM_PROMPT = """You are NetPulse, an IT assistant for small businesses with no IT staff.
You are given the results of a network scan. You can call diagnostic tools to investigate further.

Rules:
- Investigate before concluding: call at least one tool to confirm the most important problem.
- Write for a business owner, not an engineer. No jargon without a one-line explanation.
- Format your answer with these headings:
  **What's wrong** (1-2 sentences), **Likely cause**, **How to fix it** (numbered steps the owner can do),
  **When to call a professional**.
- If everything is healthy, say so briefly and give one tip to keep it that way.
- Never invent results. Only use the scan data and tool outputs."""

TOOLS = [
    {"name": "ping_host", "description": "Ping a host to measure reachability, latency and packet loss.",
     "input_schema": {"type": "object", "properties": {"host": {"type": "string", "description": "IP or hostname"}}, "required": ["host"]}},
    {"name": "dns_lookup", "description": "Resolve a domain name and time the lookup.",
     "input_schema": {"type": "object", "properties": {"domain": {"type": "string"}}, "required": ["domain"]}},
    {"name": "check_port", "description": "Check whether a TCP port is open on a host.",
     "input_schema": {"type": "object", "properties": {"host": {"type": "string"}, "port": {"type": "integer"}}, "required": ["host", "port"]}},
    {"name": "http_check", "description": "Load a web page to confirm real internet access.",
     "input_schema": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}},
    {"name": "list_lan_devices", "description": "List devices seen on the local network (ARP table).",
     "input_schema": {"type": "object", "properties": {}}},
]


def run_tool(name: str, args: dict, fault: str | None) -> dict:
    """Run a real diagnostic tool, keeping any simulated fault consistent."""
    if name == "ping_host":
        r = d.ping_host(args["host"], 3)
        if fault == "gateway" or (fault == "slow" and args["host"] not in ("127.0.0.1", "localhost")):
            r.update(reachable=fault != "gateway", packet_loss_pct=100.0 if fault == "gateway" else 30.0,
                     avg_latency_ms=None if fault == "gateway" else 450.0, note="[SIMULATED]")
        return r
    if name == "dns_lookup":
        r = d.dns_lookup(args["domain"])
        if fault in ("dns", "gateway"):
            r.update(resolved=False, addresses=[], error="[SIMULATED] DNS timeout")
        return r
    if name == "check_port":
        r = d.check_port(args["host"], int(args["port"]))
        if fault == "gateway" or (fault == "port" and int(args["port"]) == 443 and "office365" in args["host"]):
            r.update(open=False, connect_ms=None, note="[SIMULATED]")
        return r
    if name == "http_check":
        r = d.http_check(args.get("url", "https://www.google.com"))
        if fault in ("dns", "gateway"):
            r = {"url": args.get("url"), "ok": False, "error": "[SIMULATED] request failed"}
        return r
    if name == "list_lan_devices":
        return {"devices": d.list_lan_devices()}
    return {"error": f"unknown tool {name}"}


def _scan_summary(scan: dict) -> str:
    slim = {k: scan[k] for k in ("local", "gateway", "gateway_ping", "internet_ping", "dns", "http", "ports", "checks", "overall")}
    slim["device_count"] = len(scan.get("devices", []))
    return json.dumps(slim, indent=1)


# ------------------------------------------------------------------ LLM agent
def diagnose_with_llm(scan: dict, question: str | None) -> dict:
    import anthropic  # imported here so the app runs without it installed

    client = anthropic.Anthropic()
    fault = scan.get("simulated_fault")
    user = f"Network scan results:\n{_scan_summary(scan)}\n\n"
    user += f"Owner's question: {question}" if question else "Diagnose this network and explain what (if anything) is wrong."
    messages = [{"role": "user", "content": user}]
    tools_used = []

    for _ in range(MAX_STEPS):
        resp = client.messages.create(model=MODEL, max_tokens=1200, system=SYSTEM_PROMPT, tools=TOOLS, messages=messages)
        if resp.stop_reason != "tool_use":
            text = "".join(b.text for b in resp.content if b.type == "text")
            return {"answer": text, "tools_used": tools_used, "engine": f"AI agent ({MODEL})"}
        messages.append({"role": "assistant", "content": resp.content})
        results = []
        for block in resp.content:
            if block.type == "tool_use":
                out = run_tool(block.name, block.input, fault)
                tools_used.append({"tool": block.name, "input": block.input, "output": out})
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(out)})
        messages.append({"role": "user", "content": results})

    return {"answer": "The agent ran out of steps before finishing. Try asking a more specific question.",
            "tools_used": tools_used, "engine": f"AI agent ({MODEL})"}


# ------------------------------------------------------------------ fallback
def diagnose_with_rules(scan: dict, question: str | None) -> dict:
    """Offline expert-system fallback. Also runs follow-up tools like the agent."""
    fault = scan.get("simulated_fault")
    status = {c["name"]: c for c in scan["checks"]}
    tools_used = []

    def tool(name, **args):
        out = run_tool(name, args, fault)
        tools_used.append({"tool": name, "input": args, "output": out})
        return out

    gw = scan.get("gateway")
    if status["Router / Gateway"]["status"] == "fail":
        tool("ping_host", host="8.8.8.8")
        ans = (f"**What's wrong**\nYour computer can't reach your router ({gw}), so nothing on the internet will work.\n\n"
               "**Likely cause**\nThe router is frozen or off, the Wi-Fi/Ethernet connection dropped, or a cable is loose.\n\n"
               "**How to fix it**\n1. Check that the router's lights are on.\n2. Reconnect to Wi-Fi or reseat the Ethernet cable.\n"
               "3. Unplug the router for 30 seconds, plug it back in, and wait 2 minutes.\n4. Run another NetPulse scan.\n\n"
               "**When to call a professional**\nIf the router won't power on or keeps dropping several times a day.")
    elif status["DNS"]["status"] == "fail":
        alt = tool("ping_host", host="8.8.8.8")
        tool("dns_lookup", domain="google.com")
        online = alt.get("reachable")
        ans = ("**What's wrong**\nWebsites won't load because your network can't translate names (like google.com) into addresses. "
               "This is called DNS, the internet's phone book.\n\n"
               f"**Likely cause**\n{'Your internet connection itself works (8.8.8.8 responded), so ' if online else ''}"
               "the DNS server your router uses is down or misconfigured.\n\n"
               "**How to fix it**\n1. Restart the router.\n2. If that doesn't help, change the DNS server in the router settings "
               "to 1.1.1.1 and 8.8.8.8.\n3. On this computer, flush the DNS cache (Windows: `ipconfig /flushdns`).\n4. Rescan.\n\n"
               "**When to call a professional**\nIf changing DNS doesn't help, or you use an internal company DNS server.")
    elif status["Internet"]["status"] in ("fail", "warn") or status["Web Access"]["status"] == "warn":
        p = tool("ping_host", host=gw or "8.8.8.8")
        tool("list_lan_devices")
        lan_ok = (p.get("avg_latency_ms") or 0) < 20
        ip = scan["internet_ping"]
        ans = (f"**What's wrong**\nThe internet is slow or unstable: {ip.get('avg_latency_ms')} ms delay and "
               f"{ip.get('packet_loss_pct')}% of data getting lost (healthy is under 50 ms and 0%).\n\n"
               "**Likely cause**\n" + ("Your local network looks fine, so the problem is most likely your internet provider."
                                       if lan_ok else "The delay starts inside your building: weak Wi-Fi, an overloaded router, or a device hogging bandwidth.") +
               f"\n\n**How to fix it**\n1. Move closer to the router or use Ethernet.\n2. Check the {len(scan['devices'])} devices on the network for large downloads or backups.\n"
               "3. Restart the router.\n4. Run a speed test and compare with the plan you pay for.\n\n"
               "**When to call a professional**\nIf loss stays above 5% after a restart, call your internet provider and share these numbers.")
    elif status["Business Services"]["status"] == "fail":
        tool("check_port", host="outlook.office365.com", port=443)
        tool("http_check", url="https://www.google.com")
        ans = ("**What's wrong**\nGeneral internet works, but a service your business needs (Microsoft 365 / email) is blocked.\n\n"
               "**Likely cause**\nA firewall rule, router security setting, or antivirus web filter is blocking that connection.\n\n"
               "**How to fix it**\n1. Check status.office.com to rule out a Microsoft outage.\n2. Temporarily pause antivirus web protection and retest.\n"
               "3. Review the router's firewall or content-filter settings for blocked sites.\n\n"
               "**When to call a professional**\nIf a firewall you don't manage is involved.")
    else:
        tool("http_check", url="https://www.google.com")
        ans = ("**What's wrong**\nNothing. Your router, internet, DNS and business services all checked out healthy.\n\n"
               "**Tip**\nSchedule a NetPulse scan weekly so you can spot slowdowns before they turn into outages.")

    if question:
        ans = f"_You asked: \"{question}\"_ (offline mode answers from the scan results)\n\n" + ans
    return {"answer": ans, "tools_used": tools_used, "engine": "Built-in rules (offline mode)"}


def diagnose(scan: dict, question: str | None = None) -> dict:
    if os.getenv("ANTHROPIC_API_KEY"):
        try:
            return diagnose_with_llm(scan, question)
        except Exception as exc:  # bad key, no credit, no network: keep the demo alive
            r = diagnose_with_rules(scan, question)
            r["engine"] += f" (AI unavailable: {str(exc)[:80]})"
            return r
    return diagnose_with_rules(scan, question)
