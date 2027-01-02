#!/usr/bin/env python3
"""Build the global routing configuration and rules for both clients. Requires Python 3.9+ and curl."""
import argparse
import ipaddress
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

if __package__:
    from . import routes
else:
    import routes

ROOT = Path(__file__).resolve().parents[1]
META = "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/"
PRODUCTS = {
    "Claude": "anthropic",
    "OpenAI": "openai",
    "Gemini": "google-deepmind",
    "AI-Other": "category-ai-!cn",
}
SOURCES = {key: META + slug + ".list" for key, slug in PRODUCTS.items()}
SOURCES["OpenAI-Voice"] = "https://ruleset.skk.moe/Clash/ip/ai.txt"
SOURCES["YouTube"] = META + "classical/youtube.list"
FEEDS = {name: (META.replace("geosite/", "geoip/") if name.startswith("ip/") else META)
         + "classical/" + name.split("/")[-1] + ".list" for name in routes.MINIMUM}
RAW = "https://raw.githubusercontent.com/Sheltonieh/clash/refs/heads/main/rules/"
# Bootstrap sanity limits; existing outputs also provide a relative size check.
MIN_SOURCE = {"Claude": 8, "OpenAI": 10, "Gemini": 20, "AI-Other": 80, "OpenAI-Voice": 100,
              "YouTube": 100}
POLICIES = {key: policy for key, policy, _, _ in routes.ROUTES}
QX = {"DOMAIN": "host", "DOMAIN-SUFFIX": "host-suffix", "DOMAIN-KEYWORD": "host-keyword",
      "IP-CIDR": "ip-cidr", "IP-CIDR6": "ip6-cidr", "IP-ASN": "ip-asn"}
BLOCKED = set("""
googleapis.com googleapis.cn gstatic.com googleusercontent.com signalr.net bing.com
x.com sentry.io google.com microsoft.com youtube.com github.com twitter.com twimg.com
auth0.com intercom.io intercomcdn.com stripe.com cloudflare.com workos.com
""".split())
NON_AI = BLOCKED | set("""
api.x.com pbs.twimg.com www.bing.com www.youtube.com maps.googleapis.com
fonts.gstatic.com youtubei.googleapis.com youtube.googleapis.com disney.my.sentry.io
""".split())
REQUIRED = {
    "Claude": "claude.ai api.anthropic.com platform.claude.com claude.app claudeusercontent.com "
              "claudemcpcontent.com hcaptcha.com challenges.cloudflare.com",
    "OpenAI": "chatgpt.com auth.openai.com files.oaiusercontent.com cdn.workos.com js.stripe.com",
    "Gemini": "gemini.google.com generativelanguage.googleapis.com notebooklm.google.com aistudio.google.com",
    "AI-Other": "grok.com grok.x.com grokbot.com grokipedia.com api.x.ai perplexity.ai "
                "api.githubcopilot.com copilot.github.com cursor.com manus.im openrouter.ai",
}
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


class Rule(NamedTuple):
    kind: str
    value: str

    def covers(self, other):
        if self.kind == "DOMAIN-KEYWORD":
            return self.value in other.value
        if self.kind == "DOMAIN-SUFFIX" and other.kind != "DOMAIN-KEYWORD":
            return self.value == other.value or other.value.endswith("." + self.value)
        return self == other


def fetch(url):
    # Ignore user curl settings. Never accept a partial or non-HTTPS response.
    proc = subprocess.run(
        ["curl", "-q", "-fsSL", "--proto", "=https", "--max-time", "45",
         "--retry", "3", "--connect-timeout", "12", "--max-filesize", "2097152", url],
        stdout=subprocess.PIPE, check=True, timeout=200)
    return proc.stdout.decode("utf-8-sig")


def lines(text):
    for i, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if line and not line.startswith(("#", ";", "//")):
            yield i, line


def domain(kind, value):
    value = value.lower()
    if kind == "DOMAIN-KEYWORD":
        if re.fullmatch(r"[a-z0-9._-]{3,100}", value):
            return Rule(kind, value)
    elif kind in ("DOMAIN", "DOMAIN-SUFFIX"):
        labels = value.split(".")
        if (len(value) <= 253 and len(labels) >= 2 and not labels[-1].isdigit()
                and all(LABEL.fullmatch(label) for label in labels)):
            return Rule(kind, value)
    raise ValueError(f"unsupported domain rule: {kind},{value}")


def ip_rule(line):
    fields = [s.strip() for s in line.split(",")]
    if len(fields) not in (2, 3) or fields[2:] not in ([], ["no-resolve"]):
        raise ValueError(f"invalid IP fields: {line}")
    kind, value = fields[:2]
    if kind == "IP-ASN":
        if value != "399358":
            raise ValueError(f"unexpected ASN: {value}")
        return Rule(kind, value)
    net = ipaddress.ip_network(value, strict=True)
    if (kind != {4: "IP-CIDR", 6: "IP-CIDR6"}[net.version] or "/" not in value
            or not net.is_global or net.is_multicast or net.prefixlen < (16 if net.version == 4 else 32)):
        raise ValueError(f"invalid or overly broad IP rule: {line}")
    return Rule(kind, str(net))


def youtube_rule(line):
    if line.startswith(("IP-CIDR,", "IP-CIDR6,")):
        return ip_rule(line)
    if line.count(",") != 1:
        raise ValueError(f"invalid YouTube rule: {line}")
    kind, value = map(str.strip, line.split(","))
    # The upstream explicitly lists the .youtube top-level domain.
    if (kind, value) == ("DOMAIN-SUFFIX", "youtube"):
        return Rule(kind, value)
    if kind == "DOMAIN-KEYWORD" and value != "youtube":
        raise ValueError(f"unexpected YouTube keyword: {value}")
    return domain(kind, value)


def regex_rules(name, number, pattern, skipped):
    """Convert only reviewed hosts. Never run an upstream expression locally."""
    if not pattern:
        raise ValueError("empty domain regex")
    if (name, pattern) in routes.EXPAND:
        return {domain("DOMAIN", host) for host in routes.EXPAND[name, pattern]}
    if pattern in routes.SKIP.get(name, ()):
        print(f"{name} reviewed regex omitted: {pattern}")
    else:
        skipped.append((number, pattern))
    return set()


def warn_skipped(name, skipped):
    if not skipped:
        return
    # Keep annotations bounded even if an entire feed changes format.
    examples = " | ".join(f"line {i}: {pattern[:200]}" for i, pattern in skipped[:3])
    message = f"{name}: skipped {len(skipped)} unreviewed domain patterns. {examples}"
    if os.environ.get("GITHUB_ACTIONS") == "true":
        data = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::warning title=Skipped upstream domain regex::{data}", flush=True)
    else:
        print(f"WARNING: {message}", file=sys.stderr)


def parse_source(key, text, *, skipped=None):
    rules = set()
    if skipped is None:
        skipped = []
    count = 0
    for i, line in lines(text):
        # Announced totals count input lines, minimum sizes count usable rules.
        count += 1
        try:
            if key == "OpenAI-Voice":
                rule = ip_rule(line)
            elif match := re.fullmatch(r"(?:DOMAIN-REGEX,|regexp:)(.*)", line):
                rules.update(regex_rules(key, i, match[1].strip(), skipped))
                continue
            elif key == "YouTube":
                if not line.startswith(("DOMAIN,", "DOMAIN-SUFFIX,")):
                    raise ValueError(f"unexpected geosite rule: {line}")
                rule = youtube_rule(line)
            elif line.startswith("+."):
                rule = domain("DOMAIN-SUFFIX", line[2:])
            else:
                # A plain geosite entry is an exact host, not a wildcard.
                rule = domain("DOMAIN", line)
        except ValueError as error:
            raise ValueError(f"{key} upstream line {i}: {error}") from error
        rules.add(rule)
    warn_skipped(key, skipped)
    if key in ("OpenAI-Voice", "YouTube"):
        size = re.search(r"(?m)^# (?:Size|TOTAL):\s*(\d+)\s*$", text)
        if size and int(size[1]) != count:
            raise ValueError(f"{key} announced {size[1]} entries, received {count}")
    if not MIN_SOURCE[key] <= len(rules) <= 10000:
        raise ValueError(f"{key} unexpected upstream size: {len(rules)}")
    return rules


def extras(directory):
    groups = {key: set() for key in (*PRODUCTS, "Claude-IP", "Exclude")}
    for file in ("Claude-Extra.list", "AI-Extra.list"):
        section = "Claude" if file == "Claude-Extra.list" else None
        for i, line in lines((directory / file).read_text(encoding="utf-8-sig")):
            if file == "AI-Extra.list" and line in ("[OpenAI]", "[Gemini]", "[AI-Other]", "[Exclude]"):
                section = line[1:-1]
                continue
            try:
                if section == "Claude" and line.startswith("IP-"):
                    groups["Claude-IP"].add(ip_rule(line))
                else:
                    if not section or line.count(",") != 1:
                        raise ValueError(f"missing section or invalid rule: {line}")
                    kind, value = map(str.strip, line.split(","))
                    groups[section].add(domain(kind, value))
            except ValueError as error:
                raise ValueError(f"{file}:{i}: {error}") from error
    priority = (directory / "YouTube-Priority.list").read_text(encoding="utf-8-sig")
    groups["YouTube-Priority"] = {youtube_rule(line) for _, line in lines(priority)}
    networks = (directory / "YouTube-IP.list").read_text(encoding="utf-8-sig")
    groups["YouTube-IP"] = {ip_rule(line) for _, line in lines(networks)}
    return groups


def youtube_groups(upstream, priority, ai):
    # Keep the three precedence levels separate. Never promote shared CDN
    # suffixes or a substring keyword ahead of Google, Test and AI.
    shared = {"gvt1.com", "gvt2.com", "ggpht.com", "ggpht.cn"}
    protected = (BLOCKED - {"youtube.com"}) | {
        "l.google.com", "maps.googleapis.com", "fonts.gstatic.com", "lh3.googleusercontent.com",
        "speed.cloudflare.com", "speedtest.net", "accounts.google.com",
    }
    if not priority or any(r.kind not in ("DOMAIN", "DOMAIN-SUFFIX") or r.value in shared
                           for r in priority):
        raise ValueError("invalid YouTube priority domains")
    ips = {r for r in upstream if r.kind in ("IP-CIDR", "IP-CIDR6")}
    # Shared Google avatar hosts belong to Google. Dedicated YouTube hosts
    # such as yt3.ggpht.com are in the earlier priority list.
    other = {r for r in upstream - ips if r.value not in shared}
    ai_domains = set().union(*(ai[key] for key in PRODUCTS))
    for r in priority | other:
        if (r.kind not in ("DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD")
                or any(r.covers(Rule("DOMAIN", h)) for h in protected)
                or any(r.covers(x) or x.covers(r) for x in ai_domains)):
            raise ValueError(f"YouTube domain conflict: {r}")
    ai_nets = [ipaddress.ip_network(r.value) for key in ("Claude-IP", "OpenAI-Voice")
               for r in ai[key] if r.kind != "IP-ASN"]
    for r in ips:
        net = ipaddress.ip_network(r.value)
        if any(net.version == n.version and net.overlaps(n) for n in ai_nets):
            raise ValueError(f"YouTube network overlaps AI: {net}")
    # A priority host does not replace a broader fallback suffix.
    fallback = {r for r in other if not any(p.covers(r) for p in priority)}
    return {"YouTube-Priority": priority, "YouTube-IP": ips, "YouTube": fallback}


def classify(sources, local):
    result = {}
    assigned = {}
    for key in PRODUCTS:
        candidates = local[key].copy()
        for r in sources[key]:
            if any(x.covers(r) for x in local["Exclude"]):
                continue
            if any(r.covers(x) for x in local["Exclude"]):
                raise ValueError(f"cannot exclude a narrower host under {r}")
            candidates.add(r)
        kept = set()
        for r in sorted(candidates):
            if any(r.covers(Rule("DOMAIN", h)) for h in NON_AI):
                raise ValueError(f"{key} may capture non-AI traffic: {r}")
            if any(x != r and x.covers(r) for x in candidates):
                continue
            if any(x.covers(r) for x in assigned):
                continue
            for x, owner in assigned.items():
                if r.covers(x):
                    raise ValueError(f"{key} {r} would subsume {owner} {x}")
            kept.add(r)
        result[key] = kept
        assigned.update(dict.fromkeys(kept, key))

    for key, hosts in REQUIRED.items():
        for host in hosts.split():
            owners = {k for r, k in assigned.items() if r.covers(Rule("DOMAIN", host))}
            if owners != {key}:
                raise ValueError(f"{host} expected {key}, found {sorted(owners)}")

    # Sukka contains both voice networks and Anthropic's ASN. Never send an
    # unidentified ASN to the shared policy, even if upstream adds one later.
    result["Claude-IP"] = local["Claude-IP"].copy()
    voice = set()
    for r in sources["OpenAI-Voice"]:
        if r.kind == "IP-ASN":
            result["Claude-IP"].add(r)
        else:
            voice.add(ipaddress.ip_network(r.value))
    if {r.kind for r in result["Claude-IP"]} != {"IP-CIDR", "IP-CIDR6", "IP-ASN"}:
        raise ValueError("Claude-IP requires IPv4, IPv6 and AS399358")
    claude = [ipaddress.ip_network(r.value) for r in result["Claude-IP"] if r.kind != "IP-ASN"]
    for net in voice:
        if any(net.version == c.version and net.overlaps(c) for c in claude):
            raise ValueError(f"voice network overlaps Claude-IP: {net}")
    result["OpenAI-Voice"] = set()
    for version, kind in ((4, "IP-CIDR"), (6, "IP-CIDR6")):
        for net in ipaddress.collapse_addresses(n for n in voice if n.version == version):
            result["OpenAI-Voice"].add(ip_rule(f"{kind},{net}"))
    result.update(youtube_groups(sources["YouTube"] | local["YouTube-IP"],
                                 local["YouTube-Priority"], result))
    return result


def network(name, line):
    kind, value, *args = map(str.strip, line.split(","))
    if (kind not in ("IP-CIDR", "IP-CIDR6") or "/" not in value
            or args not in ([], ["no-resolve"])):
        raise ValueError(f"invalid network: {line}")
    # Historic local /24 entries have host bits set. MetaCubeX uses IP-CIDR
    # for both families, so identify the protocol from the address itself.
    net = ipaddress.ip_network(value, strict=name not in ("Check", "Direct", "Proxy"))
    expected = "IP-CIDR" if net.version == 4 else "IP-CIDR6"
    if kind != expected and not (name.startswith("ip/") and kind == "IP-CIDR"):
        raise ValueError(f"invalid address family: {line}")
    minimum = 14 if name == "ip/facebook" else 16
    if (not net.is_global or net.is_multicast
            or (net.prefixlen < (minimum if net.version == 4 else 32)
                and (name, str(net)) != ("Apple-IP", "17.0.0.0/8"))):
        raise ValueError(f"invalid network range: {line}")
    return Rule(expected, str(net))


def classical(name, text, *, local=False, skipped=None):
    result = set()
    if skipped is None:
        skipped = []
    for i, line in lines(text):
        try:
            if line.startswith("IP-"):
                if not local and not name.startswith("ip/"):
                    raise ValueError("IP in a geosite source")
                result.add(network(name, line))
                continue
            if name.startswith("ip/") or name.endswith("-IP"):
                raise ValueError("expected network")
            kind, value = map(str.strip, line.split(",", 1))
            if kind == "DOMAIN-REGEX" and not local:
                result.update(regex_rules(name, i, value, skipped))
            elif kind == "DOMAIN-SUFFIX" and value in routes.TLDS.get(name, "").split():
                result.add(Rule(kind, value))
            elif kind in ("DOMAIN", "DOMAIN-SUFFIX") or (local and kind == "DOMAIN-KEYWORD"):
                if value.lower() in ("co.uk", "co.jp", "com.cn", "amazonaws.com", "akamai.net",
                                     "akamaized.net", "cloudfront.net") or (
                        value.lower() == "myqcloud.com" and name not in ("Direct", "geolocation-cn")):
                    raise ValueError(f"shared domain: {value}")
                result.add(domain(kind, value))
            else:
                raise ValueError(f"unexpected rule: {line}")
        except ValueError as error:
            raise ValueError(f"{name}:{i}: {error}") from error
    warn_skipped(name, skipped)
    minimum = 1 if local else routes.MINIMUM[name]
    if not minimum <= len(result) <= (20000 if name == "geolocation-cn" else 5000):
        raise ValueError(f"{name} unexpected source size: {len(result)}")
    return result


def covered(rule, seen):
    if rule in seen:
        return True
    if rule.kind in ("DOMAIN", "DOMAIN-SUFFIX"):
        labels = rule.value.split(".")
        return any(("DOMAIN-SUFFIX", ".".join(labels[i:])) in seen for i in range(len(labels)))
    return False


def check_networks(groups):
    # Check for overlaps across policies, including feeds which changed since
    # the previous run. The Test /24 is an intentional exception to Google.
    previous = {4: [], 6: []}
    for key in POLICIES:
        current = []
        for rule in sorted(groups[key]):
            if not rule.kind.startswith("IP-CIDR"):
                continue
            net = ipaddress.ip_network(rule.value)
            for owner, first in previous[net.version]:
                if not net.overlaps(first):
                    continue
                if key in ("Proxy", "Direct") and net.subnet_of(first):
                    groups[key].remove(rule)
                    break
                if (owner, key) == ("Test-IP", "Google-IP") and net.supernet_of(first):
                    continue
                raise ValueError(f"network overlap: {owner} {first} and {key} {net}")
            else:
                current.append((key, net))
        for owner, net in current:
            previous[net.version].append((owner, net))


def assemble(sources, directory):
    groups = classify(sources, extras(directory))
    seen = set()
    for key, _, feeds, local in routes.ROUTES:
        if key not in groups:
            rules = set().union(*(sources[name] for name in feeds))
            for name in local:
                content = (directory / (name + ".list")).read_text(encoding="utf-8-sig")
                addition = classical(name, content, local=True)
                if name == "Check":
                    addition = {r for r in addition if r.kind.startswith("IP-") == (key == "Test-IP")}
                rules.update(addition)
            if key == "China":
                rules.add(Rule("DOMAIN-SUFFIX", "cn"))
            if key == "Google":
                # The upstream Google set includes the regional YouTube sites.
                rules = {r for r in rules if not covered(r, groups["YouTube"])}
            groups[key] = set()
            # Prefer a parent suffix within one policy, never across priorities.
            for rule in sorted(rules, key=lambda r: (r.kind != "DOMAIN-SUFFIX", r.value.count("."), r)):
                if rule.kind.startswith("IP-") or not covered(rule, seen):
                    groups[key].add(rule)
                    seen.add(rule)
        else:
            for rule in groups[key]:
                if covered(rule, seen):
                    raise ValueError(f"{key} shadowed by an earlier rule: {rule}")
            seen.update(groups[key])
        if not groups[key]:
            raise ValueError(f"{key} would be empty")
    check_networks(groups)
    return groups


def configurations(groups, root):
    outputs = {Path("rules") / name: data for name, data in render(groups).items()}
    ini = Path("clash-all-global.ini")
    marker = ";2、策略组"
    existing = (root / ini).read_text(encoding="utf-8")
    if existing.count(marker) != 1:
        raise ValueError("missing or duplicated INI policy section")
    tail = existing[existing.index(marker):]
    names = {line.split("=", 1)[1].split(chr(96), 1)[0] for line in tail.splitlines()
             if line.startswith("custom_proxy_group=")}
    if not set(POLICIES.values()) <= names:
        raise ValueError(f"missing policies: {set(POLICIES.values()) - names}")
    lines_ini = [";1、分流规则（由 scripts/generate_rules.py 生成，优先级见 scripts/routes.py）",
                 "; 局域网固定直连，不受国内、国外的出口选择影响。"]
    local_qx = []
    for kind, value in routes.LAN:
        suffix = ",no-resolve" if kind.startswith("IP-") else ""
        lines_ini.append(f"ruleset=DIRECT,[]{kind},{value}{suffix}")
        local_qx.append(f"{QX[kind]}, {value}, direct")
    lines_ini.append("")
    # One resource lets a phone pick up future order changes atomically.
    mobile = ["# Generated by scripts/generate_rules.py. Do not set force-policy.",
              "# https://github.com/MetaCubeX/meta-rules-dat + local rules",
              "# OpenAI Voice adapted from Sukka's Ruleset (AGPL-3.0) - " + SOURCES["OpenAI-Voice"]]
    for key, policy in POLICIES.items():
        lines_ini.append(f"ruleset={policy},{RAW}clash/{key}.list")
        if key == "Claude-IP":
            lines_ini += ["; Subconverter 0.9.0 忽略外部 IP-ASN，内联补齐。",
                          "ruleset=🟠 Claude,[]IP-ASN,399358,no-resolve"]
        plain = policy.split(" ", 1)[1]
        mobile.append("# " + key)
        mobile.extend(f"{QX[k]}, {v}, {plain}" for k, v in sorted(groups[key]))
    lines_ini += ["ruleset=➡️ 国内,[]GEOIP,CN,no-resolve", "ruleset=🌍 国外,[]FINAL"]
    outputs[ini] = "\n".join(lines_ini) + "\n\n" + tail
    outputs[Path("rules/quantumultx/Global.list")] = "\n".join(mobile) + "\n"
    policy_names = "、".join(dict.fromkeys(p.split(" ", 1)[1] for p in POLICIES.values()))
    lan_block = "\n".join(local_qx)
    outputs[Path("quantumultx-global.conf")] = (
        "# 合并片段。沿用已有 [policy]，请核对以下策略名（不带图标）。\n"
        f"# {policy_names}\n"
        "# 已含 AI 和 YouTube。请勿重复订阅或为全局资源设置 force-policy。\n"
        "[filter_remote]\n"
        f"{RAW}quantumultx/Global.list, tag=全局分流, update-interval=86400, opt-parser=false, enabled=true\n"
        "\n[filter_local]\n"
        "# 已有局域网直连时只补缺失项，保留设备专用规则。\n"
        f"{lan_block}\n\n"
        "# 放在本地规则末尾，只保留一条 final。\n"
        "geoip, cn, 国内\nfinal, 国外\n")
    return outputs


def render(groups):
    outputs = {}
    origins = {key: (feeds, local) for key, _, feeds, local in routes.ROUTES}
    for key, policy in POLICIES.items():
        if not groups[key]:
            raise ValueError(f"{key} would be empty")
        rules = sorted(groups[key])
        header = ["# Generated by scripts/generate_rules.py. Do not edit."]
        if key == "YouTube-Priority":
            header.append("# Source: list/YouTube-Priority.list | before Test and Google")
        elif key == "YouTube-IP":
            header.append("# Source: list/YouTube-IP.list | before Google-IP")
        elif key == "YouTube":
            header.append("# Source: " + SOURCES["YouTube"])
            header.append("# After Google and Test")
        elif key in PRODUCTS:
            header.append("# Source: " + SOURCES[key] + " + local overrides")
        elif key == "Claude-IP":
            header.append("# https://platform.claude.com/docs/en/api/ip-addresses + AS399358")
        elif key == "OpenAI-Voice":
            header += ["# Adapted from Sukka's Ruleset (AGPL-3.0) - " + SOURCES[key],
                       "# https://github.com/SukkaW/Surge | https://openai.com/chatgpt-voice.json"]
        else:
            feeds, local = origins[key]
            header.extend("# Source: " + FEEDS[name] for name in feeds)
            header.extend("# Source: list/" + name + ".list" for name in local)
        clash = [f"{k},{v}" + (",no-resolve" if k.startswith("IP-") else "") for k, v in rules]
        qx = [f"{QX[k]}, {v}, {policy}" for k, v in rules]
        for client, rows in (("clash", clash), ("quantumultx", qx)):
            outputs[Path(client) / (key + ".list")] = "\n".join(header + rows) + "\n"
    return outputs


def publish(directory, outputs, check=False):
    changes = {}
    for rel, content in outputs.items():
        path = directory / rel
        old = path.read_bytes() if path.exists() else None
        if old is not None:
            previous = sum(1 for _ in lines(old.decode("utf-8")))
            current = sum(1 for _ in lines(content))
            if not previous * 0.65 <= current <= previous * 1.75:
                raise ValueError(f"{rel} abnormal size change: {previous} -> {current}")
        if old != content.encode("utf-8"):
            changes[rel] = old
    if check and changes:
        raise ValueError("outdated files: " + ", ".join(map(str, changes)))
    if not changes:
        print(f"All {len(outputs)} outputs are up to date.")
        return
    # No output changes until every input and size check has passed.
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        for rel in changes:
            (directory / rel.parent).mkdir(parents=True, exist_ok=True)
            (Path(tmp) / rel.parent).mkdir(parents=True, exist_ok=True)
            (Path(tmp) / rel).write_bytes(outputs[rel].encode("utf-8"))
        written = []
        try:
            for rel in changes:
                (Path(tmp) / rel).replace(directory / rel)
                written.append(rel)
        except OSError:
            for rel in written:
                if changes[rel] is None:
                    (directory / rel).unlink()
                else:
                    (directory / rel).write_bytes(changes[rel])
            raise
    return len(changes)


def load_sources(source_dir=None, regex_report=None):
    feeds = {**SOURCES, **FEEDS}
    # One list per worker input. Preserve full patterns, not the truncated log samples.
    skipped = {name: [] for name in feeds}

    def read(item):
        name, url = item
        filename = ("ip-" if name.startswith("ip/") else "") + url.split("/")[-1]
        print(f"Reading {name}: {url}", flush=True)
        data = ((source_dir / filename).read_text(encoding="utf-8-sig")
                if source_dir else fetch(url))
        parse = parse_source if name in SOURCES else classical
        return name, parse(name, data, skipped=skipped[name])

    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            return dict(pool.map(read, feeds.items()))
    finally:
        # Report observations even when a separate feed or validation fails.
        if regex_report:
            report = {name: rows for name, rows in skipped.items() if rows}
            try:
                regex_report.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
            except OSError as error:
                print(f"::warning::Could not save regex report ({error.strerror})", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare without writing rule outputs")
    parser.add_argument("--source-dir", type=Path, help="offline inputs named after URL basenames")
    parser.add_argument("--regex-report", type=Path, help="write unreviewed domain patterns as JSON")
    args = parser.parse_args()
    sources = load_sources(args.source_dir, args.regex_report)
    groups = assemble(sources, ROOT / "list")
    for key in POLICIES:
        print(f"{key}: {len(groups[key])} -> {POLICIES[key]}")
    changed = publish(ROOT, configurations(groups, ROOT), args.check)
    if changed:
        print(f"Updated {changed} files.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"Rule update failed: {exc}")
