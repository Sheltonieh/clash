"""Convert this build's local lists, validate the YAML and exercise Mihomo offline."""
import argparse
import csv
import ipaddress
import itertools
import json
import re
import shutil
import socket
import struct
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = "https://raw.githubusercontent.com/Sheltonieh/clash/refs/heads/main/rules/clash/"
LOOPBACK = "127.0.0.1"
REGIONS = {
    "美国": ["美国01", "美国 波特兰", "US03"],
    "台湾": ["台湾01 ISP家宽", "TAIWAN 02"],
    "香港": ["香港01"], "日本": ["日本01"], "新加坡": ["新加坡02"],
    "韩国": ["韩国01", "首尔02"], "其他": ["英国01", "AUS 01", "RUSSIA 02"],
}
NODES = [node for nodes in REGIONS.values() for node in nodes]
MULTIPLIERS = ["香港04 3x流量", "美国02 ×2", "日本05 1.5倍"]
NOTICES = ["支持AI:新加坡/马来/美国/台湾", "剩余流量 100GB", "香港 套餐到期"]
LAN_TEST = "LAN-CHECK"


def prepare_ini(work):
    # Never fetch the already published lists from main. Derive an independent
    # expected rule sequence from the INI and the raw lines before conversion.
    ini = (ROOT / "clash-all-global.ini").read_text(encoding="utf-8")
    expected, groups, policies = [], {}, set()
    (work / "candidate").mkdir()
    for line in ini.splitlines():
        if line.startswith("custom_proxy_group="):
            name, kind, *_ = line.split("=", 1)[1].split("`")
            groups[name] = kind
        if not line.startswith("ruleset="):
            continue
        policy, ref = line[8:].split(",", 1)
        policies.add(policy)
        if ref.startswith("[]"):
            rows = ["MATCH" if ref == "[]FINAL" else ref[2:]]
        else:
            name = ref.removeprefix(RAW)
            if not ref.startswith(RAW) or not re.fullmatch(r"[A-Za-z0-9-]+\.list", name):
                raise ValueError(f"Unexpected ruleset URL: {ref}")
            source = ROOT / "rules/clash" / name
            shutil.copyfile(source, work / "candidate" / name)
            ini = ini.replace(ref, "candidate/" + name)
            rows = source.read_text(encoding="utf-8").splitlines()
        for row in rows:
            if not row or row.startswith("#"):
                continue
            # v0.9.0 drops this external ASN. Its inline copy follows the CIDRs.
            if ref == RAW + "Claude-IP.list" and row == "IP-ASN,399358,no-resolve":
                continue
            parts = row.split(",")
            parts.insert(2, policy)
            expected.append(",".join(parts))
    if not policies <= groups.keys() | {"DIRECT"} or {"DIRECT", "GLOBAL", "REJECT", LAN_TEST} & groups.keys():
        raise ValueError("All tested rules must target isolated proxy groups")
    (work / "config").mkdir()
    (work / "config/check.ini").write_text(ini, encoding="utf-8")
    return expected, groups


def check_conversion(config, expected, types):
    if config["rules"].count("IP-ASN,399358,🟠 Claude,no-resolve") != 1:
        raise ValueError("Converted YAML must contain exactly one Claude AS399358 rule")
    for i, (want, got) in enumerate(itertools.zip_longest(expected, config["rules"]), 1):
        if want != got:
            raise ValueError(f"Converted rule {i}: expected {want!r}, got {got!r}")
    groups = {g["name"]: g for g in config["proxy-groups"]}
    if len(groups) != len(config["proxy-groups"]) or {n: g["type"] for n, g in groups.items()} != types:
        raise ValueError("Subconverter changed the group names or types")
    if (set(groups["🟠 Claude"]["proxies"]) != set(NODES)
            or groups["✨ AI"]["proxies"][0] != "🟠 Claude"):
        raise ValueError("Claude node filter or AI group reference changed")
    for region, nodes in {**REGIONS, "所有": NODES}.items():
        actual = groups[region + "-自动"]["proxies"]
        if set(actual) != set(nodes):
            raise ValueError(f"Unexpected automatic group members: {region} {actual}")
    for name, first in {"🌍 国外": "所有-自动", "🎬 流媒体": "🌍 国外",
                        "🔍 Google": "🌍 国外", "🗣️ 社交媒体": "🌍 国外"}.items():
        if groups[name]["proxies"][0] != first:
            raise ValueError(f"{name} should default to {first}")
    print(f"Subconverter verified {len(expected)} ordered rules and {len(groups)} groups.", flush=True)


def convert(tools, work):
    # The offline log-reader tests run before CI installs PyYAML.
    import yaml

    source = tools / "subconverter"
    for name in ("base", "snippets", "rules"):
        shutil.copytree(source / name, work / name)
    shutil.copy2(source / "subconverter", work / "subconverter")
    shutil.copyfile(source / "pref.example.toml", work / "pref.toml")
    expected, groups = prepare_ini(work)
    nodes = [{"name": name, "type": "ss", "server": LOOPBACK, "port": 1080 + i,
              "cipher": "aes-128-gcm", "password": "dummy", "udp": True}
             for i, name in enumerate([*NODES, *MULTIPLIERS, *NOTICES])]
    (work / "sample.yaml").write_text(yaml.safe_dump({"proxies": nodes}, allow_unicode=True),
                                      encoding="utf-8")
    (work / "generate.ini").write_text(
        "[audit]\npath=converted.yaml\ntarget=clash\nnew_name=true\nemoji=false\n"
        "config=config/check.ini\nurl=sample.yaml\n", encoding="utf-8")
    result = subprocess.run([work / "subconverter", "-g", "--artifact", "audit"], cwd=work,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
    output = work / "converted.yaml"
    if result.returncode or not output.is_file():
        raise RuntimeError("Subconverter failed:\n" + result.stdout.decode(errors="replace")[-2000:])
    config = yaml.safe_load(output.read_text(encoding="utf-8"))
    check_conversion(config, expected, groups)
    return config


def load_cases():
    cases = {}
    with (ROOT / "tests/mihomo_cases.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            key = row["protocol"], row["host"], int(row["port"])
            if key in cases or not row["policy"]:
                raise ValueError(f"Duplicate or incomplete routing case: {row}")
            cases[key] = row["policy"]
    counts = Counter(proto for proto, _, _ in cases)
    if counts != {"TCP": 78, "UDP": 22}:
        raise ValueError(f"Expected 78 TCP and 22 UDP cases, got {counts}")
    return cases


def address(host, port):
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        domain = host.encode("ascii")
        data = bytes([3, len(domain)]) + domain
    else:
        data = bytes([1 if ip.version == 4 else 4]) + ip.packed
    return data + struct.pack("!H", port)


def receive(sock, size):
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise ConnectionError("Unexpected EOF during SOCKS5 negotiation")
        data.extend(chunk)
    return data


def request(sock, command, destination):
    sock.sendall(b"\x05\x01\x00")
    if receive(sock, 2) != b"\x05\x00":
        raise ConnectionError("SOCKS5 negotiation failed")
    sock.sendall(bytes([5, command, 0]) + destination)
    reply = receive(sock, 4)
    if reply[:3] != b"\x05\x00\x00" or reply[3] not in (1, 4):
        raise ConnectionError(f"Unexpected SOCKS5 reply: {reply.hex()}")
    receive(sock, 4 if reply[3] == 1 else 16)
    return struct.unpack("!H", receive(sock, 2))[0]


HIT = re.compile(r"\[(TCP|UDP)\] \S+ --> (\[[^\]]+\]|[^ :]+):(\d+) match .+? using (.+?)\[REJECT\]")


def wait_for_hit(proc, log, key, expected):
    deadline = time.monotonic() + 5
    pending = bytearray()
    while proc.poll() is None and time.monotonic() < deadline:
        # A growing file can hit EOF mid-record, even inside a UTF-8 codepoint.
        # Keep those bytes until the writer finishes the line.
        chunk = log.readline()
        pending.extend(chunk)
        if not chunk.endswith(b"\n"):
            time.sleep(0.01)
            continue
        hit = HIT.search(pending.decode("utf-8"))
        pending.clear()
        if not hit:
            continue
        protocol, host, dest, policy = hit.groups()
        actual = protocol, host.strip("[]"), int(dest)
        if actual != key or policy != expected:
            raise ValueError(f"Expected {key} using {expected!r}, got {actual} using {policy!r}")
        return
    raise RuntimeError(f"No routing result for {key} (Mihomo exit code: {proc.poll()})")


def verify_routes(proc, port, log, cases):
    deadline = time.monotonic() + 10
    while f"SOCKS proxy listening at: {LOOPBACK}:{port}" not in log.read_text(errors="replace"):
        if proc.poll() is not None or time.monotonic() > deadline:
            raise RuntimeError("Mihomo listener failed to start")
        time.sleep(0.05)

    def connect():
        return socket.create_connection((LOOPBACK, port), timeout=3)

    # A SOCKS acknowledgement can precede routing. Keep each client socket
    # alive until its exact decision is logged, including the first connection.
    with connect() as control, log.open("rb") as events:
        udp_port = request(control, 3, address("0.0.0.0", 0))
        for key, expected in cases.items():
            protocol, host, target_port = key
            destination = address(host, target_port)
            if protocol == "UDP":
                with socket.socket(type=socket.SOCK_DGRAM) as sock:
                    sock.sendto(b"\x00\x00\x00" + destination + b"test", (LOOPBACK, udp_port))
                    wait_for_hit(proc, events, key, expected)
            else:
                with connect() as sock:
                    request(sock, 1, destination)
                    sock.sendall(b"test")
                    wait_for_hit(proc, events, key, expected)
    print(f"Mihomo passed all {len(cases)} routing cases.")


def simulate(command, work, config, cases):
    with socket.socket() as sock:
        sock.bind((LOOPBACK, 0))
        port = sock.getsockname()[1]
    # Map the built-in DIRECT target to a REJECT-only group in the simulation.
    # The original YAML, including the real DIRECT target, was validated with -t.
    rules = [rule.replace(",DIRECT", "," + LAN_TEST) for rule in config["rules"]]
    names = [g["name"] for g in config["proxy-groups"]] + [LAN_TEST]
    isolated = {"socks-port": port, "allow-lan": False, "bind-address": LOOPBACK,
                "mode": "rule", "ipv6": True, "log-level": "info", "rules": rules,
                "proxy-groups": [{"type": "select", "name": name, "proxies": ["REJECT"]}
                                 for name in names]}
    path = work / "isolated.yaml"
    path.write_text(json.dumps(isolated, ensure_ascii=False), encoding="utf-8")
    log = work / "mihomo.log"
    with log.open("wb") as out:
        proc = subprocess.Popen([*command, "-f", path], cwd=work, stdout=out, stderr=subprocess.STDOUT)
        try:
            local = {("TCP", host, 443): LAN_TEST for host in (
                "router.lan", "printer.local", "nas.home.arpa", "localhost",
                "10.1.2.3", "192.168.1.1", "172.31.255.1", "169.254.1.2",
                "127.0.0.1", "::1", "fd00::42", "fe80::1")}
            verify_routes(proc, port, log, {**cases, **local})
        except Exception:
            print(log.read_text(encoding="utf-8", errors="replace")[-3000:])
            raise
        finally:
            if proc.poll() is None:
                proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tools", type=Path, help="directory with subconverter/, mihomo and GeoIP files")
    tools = parser.parse_args().tools.resolve()
    cases = load_cases()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        config = convert(tools, work)
        for name in ("geoip.metadb", "asn.mmdb"):
            shutil.copyfile(tools / name, work / name)
        command = [tools / "mihomo", "-d", work]
        subprocess.run([*command, "-t", "-f", work / "converted.yaml"], cwd=work, check=True, timeout=30)
        simulate(command, work, config, cases)


if __name__ == "__main__":
    main()
