"""NetPulse network diagnostics.

Uses only the Python standard library so it runs on Windows, macOS and Linux
without extra installs. Every check returns a dict with:
    name, status ("ok" | "warn" | "fail"), summary, details
"""
from __future__ import annotations

import platform
import re
import socket
import subprocess
import time
import urllib.request

IS_WINDOWS = platform.system().lower() == "windows"

# Faults you can inject for a live demo (so there is always something to diagnose)
SIMULATED_FAULTS = {
    "none": "No simulated fault",
    "dns": "DNS server not responding",
    "gateway": "Router / default gateway unreachable",
    "slow": "High latency and packet loss",
    "port": "Business web app port blocked",
}


def _run(cmd: list[str], timeout: int = 10) -> str:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (out.stdout or "") + (out.stderr or "")
    except Exception as exc:  # command missing, timeout, etc.
        return f"ERROR: {exc}"


# ---------------------------------------------------------------- basics
def get_local_info() -> dict:
    """Hostname, local IP address and operating system."""
    ip = "unknown"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))  # no packets are actually sent for UDP connect
        ip = s.getsockname()[0]
        s.close()
    except OSError:
        pass
    return {
        "hostname": socket.gethostname(),
        "local_ip": ip,
        "os": f"{platform.system()} {platform.release()}",
    }


def get_default_gateway() -> str | None:
    """Best-effort default gateway (router) lookup across operating systems."""
    system = platform.system().lower()
    if system == "windows":
        out = _run(["ipconfig"])
        for m in re.finditer(r"Default Gateway[ .]*:\s*([\d.]+)", out):
            return m.group(1)
    elif system == "darwin":
        out = _run(["route", "-n", "get", "default"])
        m = re.search(r"gateway:\s*([\d.]+)", out)
        if m:
            return m.group(1)
    else:
        out = _run(["ip", "route"])
        m = re.search(r"default via ([\d.]+)", out)
        if m:
            return m.group(1)
        try:  # fallback: /proc/net/route (hex, little-endian)
            with open("/proc/net/route") as f:
                for line in f.readlines()[1:]:
                    parts = line.split()
                    if parts[1] == "00000000":
                        g = parts[2]
                        return ".".join(str(int(g[i:i + 2], 16)) for i in (6, 4, 2, 0))
        except OSError:
            pass
    return None


# ---------------------------------------------------------------- tools
def ping_host(host: str, count: int = 4) -> dict:
    """Ping a host; returns packet loss % and average latency in ms."""
    flag = "-n" if IS_WINDOWS else "-c"
    out = _run(["ping", flag, str(count), host], timeout=count * 3 + 5)

    loss = None
    m = re.search(r"(\d+(?:\.\d+)?)%\s*(?:packet\s*)?loss", out, re.I)
    if m:
        loss = float(m.group(1))
    avg = None
    m = re.search(r"Average = (\d+)ms", out)  # Windows
    if m:
        avg = float(m.group(1))
    else:
        m = re.search(r"= [\d.]+/([\d.]+)/", out)  # Linux/macOS min/avg/max
        if m:
            avg = float(m.group(1))

    if out.startswith("ERROR") or loss is None:
        # ping missing or blocked: fall back to a TCP connect timing
        t = tcp_latency(host)
        return {"host": host, "reachable": t is not None, "packet_loss_pct": None if t else 100.0,
                "avg_latency_ms": t, "method": "tcp-fallback"}
    return {"host": host, "reachable": loss < 100, "packet_loss_pct": loss,
            "avg_latency_ms": avg, "method": "icmp"}


def tcp_latency(host: str, port: int = 443, timeout: float = 2.0) -> float | None:
    start = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return round((time.perf_counter() - start) * 1000, 1)
    except OSError:
        return None


def dns_lookup(domain: str) -> dict:
    """Resolve a domain name and time how long it takes."""
    start = time.perf_counter()
    try:
        ips = sorted({ai[4][0] for ai in socket.getaddrinfo(domain, None, socket.AF_INET)})
        return {"domain": domain, "resolved": True, "addresses": ips,
                "time_ms": round((time.perf_counter() - start) * 1000, 1)}
    except socket.gaierror as exc:
        return {"domain": domain, "resolved": False, "error": str(exc),
                "time_ms": round((time.perf_counter() - start) * 1000, 1)}


def check_port(host: str, port: int, timeout: float = 2.0) -> dict:
    """Check whether a TCP port is open on a host."""
    t = tcp_latency(host, port, timeout)
    return {"host": host, "port": port, "open": t is not None, "connect_ms": t}


def http_check(url: str = "https://www.google.com") -> dict:
    """Fetch a web page to confirm real internet access (not just ping)."""
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return {"url": url, "ok": True, "status_code": r.status,
                    "time_ms": round((time.perf_counter() - start) * 1000, 1)}
    except Exception as exc:
        return {"url": url, "ok": False, "error": str(exc)[:200]}


def list_lan_devices() -> list[dict]:
    """Devices this computer has recently talked to on the LAN (ARP table)."""
    out = _run(["arp", "-a"])
    devices = []
    if out.startswith("ERROR"):
        try:  # Linux without the arp tool
            with open("/proc/net/arp") as f:
                for line in f.readlines()[1:]:
                    p = line.split()
                    if p[3] != "00:00:00:00:00:00":
                        devices.append({"ip": p[0], "mac": p[3]})
        except OSError:
            pass
        return devices
    for line in out.splitlines():
        ip = re.search(r"(\d+\.\d+\.\d+\.\d+)", line)
        mac = re.search(r"([0-9a-fA-F]{1,2}[:-]){5}[0-9a-fA-F]{1,2}", line)
        if ip and mac and not ip.group(1).endswith(".255") and not ip.group(1).startswith("224."):
            devices.append({"ip": ip.group(1), "mac": mac.group(0).lower()})
    return devices


# ---------------------------------------------------------------- full scan
def _apply_fault(fault: str, results: dict) -> None:
    """Overwrite real results with a simulated failure for demos."""
    if fault == "dns":
        for d in results["dns"]:
            d.update(resolved=False, addresses=[], error="[SIMULATED] DNS server timed out", time_ms=5000.0)
        results["http"].update(ok=False, error="[SIMULATED] name resolution failed")
    elif fault == "gateway":
        results["gateway_ping"].update(reachable=False, packet_loss_pct=100.0, avg_latency_ms=None)
        results["internet_ping"].update(reachable=False, packet_loss_pct=100.0, avg_latency_ms=None)
        results["http"].update(ok=False, error="[SIMULATED] network unreachable")
        for p in results["ports"]:
            p.update(open=False, connect_ms=None)
        for d in results["dns"]:
            d.update(resolved=False, addresses=[], error="[SIMULATED] no route to DNS server")
    elif fault == "slow":
        results["internet_ping"].update(reachable=True, packet_loss_pct=35.0, avg_latency_ms=480.0)
        results["gateway_ping"].update(avg_latency_ms=95.0, packet_loss_pct=10.0)
        results["http"]["time_ms"] = 4200.0
    elif fault == "port":
        results["ports"][0].update(open=False, connect_ms=None)


def _grade(results: dict) -> list[dict]:
    """Turn raw results into dashboard checks with ok/warn/fail."""
    checks = []
    gw = results["gateway_ping"]
    if results["gateway"] is None:
        checks.append({"name": "Router / Gateway", "status": "warn", "summary": "Could not detect a default gateway"})
    elif not gw["reachable"]:
        checks.append({"name": "Router / Gateway", "status": "fail", "summary": f"Router {results['gateway']} is not responding"})
    else:
        lat = gw.get("avg_latency_ms")
        st = "warn" if (lat or 0) > 50 or (gw.get("packet_loss_pct") or 0) > 0 else "ok"
        checks.append({"name": "Router / Gateway", "status": st, "summary": f"Router {results['gateway']} reachable ({lat} ms, {gw.get('packet_loss_pct')}% loss)"})

    ip = results["internet_ping"]
    if not ip["reachable"]:
        checks.append({"name": "Internet", "status": "fail", "summary": "Cannot reach the internet (8.8.8.8)"})
    else:
        lat, loss = ip.get("avg_latency_ms") or 0, ip.get("packet_loss_pct") or 0
        st = "fail" if loss >= 20 or lat > 300 else "warn" if loss > 0 or lat > 100 else "ok"
        checks.append({"name": "Internet", "status": st, "summary": f"{lat} ms latency, {loss}% packet loss"})

    failed = [d["domain"] for d in results["dns"] if not d["resolved"]]
    slow = [d["domain"] for d in results["dns"] if d["resolved"] and d["time_ms"] > 300]
    if failed:
        checks.append({"name": "DNS", "status": "fail", "summary": f"Could not resolve: {', '.join(failed)}"})
    elif slow:
        checks.append({"name": "DNS", "status": "warn", "summary": f"Slow lookups: {', '.join(slow)}"})
    else:
        avg = sum(d["time_ms"] for d in results["dns"]) / len(results["dns"])
        checks.append({"name": "DNS", "status": "ok", "summary": f"All names resolved (avg {avg:.0f} ms)"})

    h = results["http"]
    if not h["ok"]:
        checks.append({"name": "Web Access", "status": "fail", "summary": "Websites are not loading"})
    else:
        st = "warn" if h["time_ms"] > 2000 else "ok"
        checks.append({"name": "Web Access", "status": st, "summary": f"Page loaded in {h['time_ms']:.0f} ms"})

    closed = [f"{p['host']}:{p['port']}" for p in results["ports"] if not p["open"]]
    checks.append({"name": "Business Services", "status": "fail" if closed else "ok",
                   "summary": f"Blocked/closed: {', '.join(closed)}" if closed else "Required services reachable"})

    checks.append({"name": "LAN Devices", "status": "ok", "summary": f"{len(results['devices'])} devices seen on the network"})
    return checks


def run_full_scan(fault: str = "none") -> dict:
    gateway = get_default_gateway()
    results = {
        "local": get_local_info(),
        "gateway": gateway,
        "gateway_ping": ping_host(gateway, 3) if gateway else {"host": None, "reachable": False, "packet_loss_pct": None, "avg_latency_ms": None},
        "internet_ping": ping_host("8.8.8.8", 4),
        "dns": [dns_lookup(d) for d in ("google.com", "microsoft.com", "wpunj.edu")],
        "http": http_check(),
        "ports": [check_port("outlook.office365.com", 443), check_port("smtp.gmail.com", 587)],
        "devices": list_lan_devices(),
        "simulated_fault": fault if fault in SIMULATED_FAULTS and fault != "none" else None,
    }
    if results["simulated_fault"]:
        _apply_fault(fault, results)
    results["checks"] = _grade(results)
    statuses = [c["status"] for c in results["checks"]]
    results["overall"] = "fail" if "fail" in statuses else "warn" if "warn" in statuses else "ok"
    return results
