#!/usr/bin/env python3
"""Build AI and YouTube rules for both clients. Requires Python 3.9+ and curl."""
import argparse
import ipaddress
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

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
SOURCES["YouTube"] = ("https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/"
                      "refs/heads/master/rule/Clash/YouTube/YouTube.list")
# Bootstrap sanity limits; existing outputs also provide a relative size check.
MIN_SOURCE = {"Claude": 8, "OpenAI": 10, "Gemini": 20, "AI-Other": 80, "OpenAI-Voice": 100,
              "YouTube": 100}
CLAUDE, AI = "🟠 Claude", "✨ AI"
POLICIES = {key: CLAUDE if key.startswith("Claude") else AI
            for key in (*PRODUCTS, "Claude-IP", "OpenAI-Voice")}
YOUTUBE = ("YouTube-Priority", "YouTube-IP", "YouTube")
POLICIES.update(dict.fromkeys(YOUTUBE, "🎬 流媒体"))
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


def parse_source(key, text):
    rules = set()
    count = 0
    for i, line in lines(text):
        try:
            if key == "YouTube":
                rule = youtube_rule(line)
            elif key == "OpenAI-Voice":
                rule = ip_rule(line)
            elif line.startswith("+."):
                rule = domain("DOMAIN-SUFFIX", line[2:])
            else:
                # A plain geosite entry is an exact host, not a wildcard.
                rule = domain("DOMAIN", line)
        except ValueError as error:
            raise ValueError(f"{key} upstream line {i}: {error}") from error
        rules.add(rule)
        count += 1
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
    other = upstream - ips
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
    result.update(youtube_groups(sources["YouTube"], local["YouTube-Priority"], result))
    return result


def render(groups):
    outputs = {}
    for key, policy in POLICIES.items():
        if not groups[key]:
            raise ValueError(f"{key} would be empty")
        rules = sorted(groups[key])
        header = ["# Generated by scripts/generate_rules.py. Do not edit."]
        if key == "YouTube-Priority":
            header.append("# Source: list/YouTube-Priority.list | before Test and Google")
        elif key in ("YouTube", "YouTube-IP"):
            header.append("# Source: " + SOURCES["YouTube"])
            header.append("# After AI, before Google" if key == "YouTube-IP" else "# After Google and Test")
        elif key in PRODUCTS:
            header.append("# Source: " + SOURCES[key] + " + local overrides")
        elif key == "Claude-IP":
            header.append("# https://platform.claude.com/docs/en/api/ip-addresses + AS399358")
        else:
            header += ["# Adapted from Sukka's Ruleset (AGPL-3.0) - " + SOURCES[key],
                       "# https://github.com/SukkaW/Surge | https://openai.com/chatgpt-voice.json"]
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
            (directory / rel.parent).mkdir(exist_ok=True)
            (Path(tmp) / rel.parent).mkdir(exist_ok=True)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare without writing")
    parser.add_argument("--source-dir", type=Path, help="offline inputs named after URL basenames")
    args = parser.parse_args()
    sources = {}
    for key, url in SOURCES.items():
        print(f"Reading {key}: {url}", flush=True)
        data = ((args.source_dir / url.split("/")[-1]).read_text(encoding="utf-8-sig")
                if args.source_dir else fetch(url))
        sources[key] = parse_source(key, data)
    groups = classify(sources, extras(ROOT / "list"))
    for key in POLICIES:
        print(f"{key}: {len(groups[key])} -> {POLICIES[key]}")
    changed = publish(ROOT / "rules", render(groups), args.check)
    if changed:
        print(f"Updated {changed} files.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"Rule update failed: {exc}")
