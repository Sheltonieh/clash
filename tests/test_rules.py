"""Offline tests. Run from the repository root with unittest discover -s tests."""
import ipaddress
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import generate_rules as gen

ROOT = gen.ROOT
BASE = "https://raw.githubusercontent.com/Sheltonieh/clash/refs/heads/main/rules/"
CLAUDE, AI = "🟠 Claude", "✨ AI"
EXPECTED = {"Claude": CLAUDE, "OpenAI": AI, "Gemini": AI, "AI-Other": AI,
            "Claude-IP": CLAUDE, "OpenAI-Voice": AI}
MEDIA = "🎬 流媒体"
YOUTUBE = ("YouTube-Priority", "YouTube-IP", "YouTube")
ALL_LISTS = {**EXPECTED, **dict.fromkeys(YOUTUBE, MEDIA)}
TYPES = {"DOMAIN": "host", "DOMAIN-SUFFIX": "host-suffix", "DOMAIN-KEYWORD": "host-keyword",
         "IP-CIDR": "ip-cidr", "IP-CIDR6": "ip6-cidr", "IP-ASN": "ip-asn"}
INI = (ROOT / "clash-all-global.ini").read_text(encoding="utf-8").splitlines()
QX = (ROOT / "quantumultx-ai.conf").read_text(encoding="utf-8").splitlines()
QX_YOUTUBE = (ROOT / "quantumultx-youtube.conf").read_text(encoding="utf-8").splitlines()


def read_rules(client, key):
    path = ROOT / "rules" / client / (key + ".list")
    return [line for line in path.read_text(encoding="utf-8").splitlines()
            if line and not line.startswith("#")]


def load_groups():
    return {key: {gen.Rule(*line.split(",")[:2]) for line in read_rules("clash", key)}
            for key in ALL_LISTS}


class Outputs(unittest.TestCase):
    def test_formats_and_parity(self):
        seen = set()
        for key, policy in ALL_LISTS.items():
            with self.subTest(key=key):
                rows = read_rules("clash", key)
                self.assertTrue(rows)
                qx = []
                for line in rows:
                    kind, value, *args = line.split(",")
                    self.assertNotIn((kind, value), seen)
                    seen.add((kind, value))
                    if key in ("YouTube-Priority", "YouTube"):
                        self.assertEqual(args, [])
                        self.assertIn(kind, ("DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD"))
                        self.assertEqual(gen.youtube_rule(line), (kind, value))
                    elif key in gen.PRODUCTS:
                        self.assertEqual(args, [])
                        self.assertEqual(gen.domain(kind, value), (kind, value))
                    else:
                        self.assertEqual(args, ["no-resolve"])
                        self.assertEqual(gen.ip_rule(line), (kind, value))
                    qx.append(f"{TYPES[kind]}, {value}, {policy}")
                self.assertEqual(read_rules("quantumultx", key), qx)

    def test_ip_partition(self):
        groups = load_groups()
        self.assertTrue({("IP-CIDR", "160.79.104.0/23"), ("IP-CIDR", "153.61.224.0/22"),
                         ("IP-CIDR6", "2607:6bc0::/48"), ("IP-ASN", "399358")}
                        <= groups["Claude-IP"])
        claude = [ipaddress.ip_network(v) for k, v in groups["Claude-IP"] if k != "IP-ASN"]
        voice = groups["OpenAI-Voice"]
        self.assertGreater(len(voice), 50)
        for r in voice:
            self.assertIn(r.kind, ("IP-CIDR", "IP-CIDR6"))
            net = ipaddress.ip_network(r.value)
            self.assertFalse(any(net.version == c.version and net.overlaps(c) for c in claude))
        self.assertEqual({k for k in groups if ("IP-ASN", "399358") in groups[k]}, {"Claude-IP"})

    def test_domains(self):
        groups = load_groups()
        all_domains = [r for k in gen.PRODUCTS for r in groups[k]]
        for r in all_domains:
            self.assertFalse(any(other != r and other.covers(r) for other in all_domains), r)
        for key, hosts in gen.REQUIRED.items():
            for host in hosts.split():
                self.assertEqual([k for k in gen.PRODUCTS if any(
                    r.covers(gen.Rule("DOMAIN", host)) for r in groups[k])], [key], host)
        for host in gen.NON_AI | {"twitter.com", "api.x.com", "fonts.googleapis.com", "auth0.com"}:
            self.assertFalse(any(r.covers(gen.Rule("DOMAIN", host)) for r in all_domains), host)

    def test_config_order_and_native_policy(self):
        remote = [line for line in QX if line.startswith("https:")]
        self.assertEqual(len(remote), 6)
        refs = [s for s in INI if s.startswith(("ruleset=" + AI + ",", "ruleset=" + CLAUDE + ","))]
        expected_ini = []
        for i, (key, policy) in enumerate(EXPECTED.items()):
            expected_ini.append(f"ruleset={policy},{BASE}clash/{key}.list")
            if key == "Claude-IP":
                expected_ini.append("ruleset=🟠 Claude,[]IP-ASN,399358,no-resolve")
            self.assertEqual(remote[i].split(", "), [BASE + "quantumultx/" + key + ".list",
                             f"tag={key}", f"force-policy={policy}", "update-interval=86400",
                             "opt-parser=false", "enabled=true"])
        self.assertEqual(refs, expected_ini)
        github = next(i for i, line in enumerate(INI)
                      if line.startswith("ruleset=") and "GitHub.list" in line)
        self.assertLess(INI.index(refs[-1]), github)

    def test_business_routes(self):
        # Minimal non-AI fixtures from the existing lists. Use the INI's real order.
        samples = {"Twitter": ["x.com", "twitter.com", "twimg.com", "grok.com"],
                   "Microsoft": ["bing.com", "microsoft.com"],
                   "Google": ["googleapis.com", "google.com", "gstatic.com", "googleusercontent.com",
                              "redirector.gvt1.com", "redirector.offline-maps.gvt1.com", "beacons.gvt2.com"],
                   "GitHub": ["githubcopilot.com", "github.com"]}
        groups = load_groups()
        routes = []
        for s in INI:
            if not s.startswith("ruleset="):
                continue
            policy, url = s[8:].split(",", 1)
            key = Path(url).stem
            if key == "Check":
                content = (ROOT / "list/Check.list").read_text(encoding="utf-8")
                for _, line in gen.lines(content):
                    if line.startswith("DOMAIN"):
                        routes.append((gen.domain(*line.split(",")), policy))
            elif key in gen.PRODUCTS or key in ("YouTube-Priority", "YouTube"):
                routes.extend((r, policy) for r in groups[key])
            elif "blackmatrix7/" in url:
                routes.extend((gen.Rule("DOMAIN-SUFFIX", d), policy) for d in samples.get(key, []))
                if key == "Google":
                    routes.append((gen.Rule("DOMAIN-KEYWORD", key.lower()), policy))
        for policy, hosts in {"🗣️ 社交媒体": "x.com api.x.com twitter.com pbs.twimg.com",
                              "🔍 Google": "maps.googleapis.com fonts.gstatic.com accounts.google.com "
                                          "drive.google.com lh3.googleusercontent.com redirector.gvt1.com "
                                          "redirector.offline-maps.gvt1.com beacons.gvt2.com",
                              "⏱️ Test": "speed.cloudflare.com speedtest.net other.l.google.com",
                              "Ⓜ️ Microsoft": "www.bing.com",
                              "🎬 流媒体": "www.youtube.com music.youtube.com www.youtube.co.jp youtu.be "
                                          "www.youtube-nocookie.com i.ytimg.com yt3.googleusercontent.com "
                                          "yt3.ggpht.com rr1---sn-test.googlevideo.com video.google.com "
                                          "youtube-ui.l.google.com wide-youtube.l.google.com "
                                          "youtube.googleapis.com youtubei.googleapis.com "
                                          "youtubeembeddedplayer.googleapis.com youtubeanalytics.googleapis.com "
                                          "youtubereporting.googleapis.com",
                              CLAUDE: "api.anthropic.com challenges.cloudflare.com",
                              AI: "api.githubcopilot.com grok.x.com grok.com gemini.google.com "
                                  "generativelanguage.googleapis.com aistudio.google.com "
                                  "notebooklm.google.com chatgpt.com"}.items():
            for host in hosts.split():
                self.assertEqual(next((p for r, p in routes if r.covers(gen.Rule("DOMAIN", host))),
                                      None), policy, host)

    def test_youtube_config_order(self):
        self.assertTrue(any(s.startswith(f"static={MEDIA},") for s in QX_YOUTUBE))
        remote = [s for s in QX_YOUTUBE if s.startswith("https:")]
        self.assertEqual(len(remote), len(YOUTUBE))
        refs = [s for s in INI if s.startswith("ruleset=") and "YouTube" in s]
        self.assertEqual(refs, [f"ruleset={MEDIA},{BASE}clash/{k}.list" for k in YOUTUBE])
        for key, line in zip(YOUTUBE, remote):
            self.assertEqual(line.split(", "), [f"{BASE}quantumultx/{key}.list", f"tag={key}",
                             f"force-policy={MEDIA}", "update-interval=86400",
                             "opt-parser=false", "enabled=true"])
        check = next(i for i, s in enumerate(INI) if s.endswith("/Check.list"))
        voice = next(i for i, s in enumerate(INI) if s.endswith("/OpenAI-Voice.list"))
        google = next(i for i, s in enumerate(INI) if s.endswith("/Google/Google.list"))
        self.assertLess(INI.index(refs[0]), check)
        self.assertIn(refs[1], INI[voice + 1:google])
        self.assertGreater(INI.index(refs[2]), google)

    def test_youtube_partition(self):
        groups = load_groups()
        priority, ips, fallback = (groups[k] for k in YOUTUBE)
        self.assertEqual(priority, gen.extras(ROOT / "list")["YouTube-Priority"])
        self.assertTrue(all(r.kind in ("DOMAIN", "DOMAIN-SUFFIX") for r in priority))
        self.assertFalse(any(p.covers(r) for p in priority for r in fallback))
        self.assertIn(("DOMAIN", "yt3.googleusercontent.com"), priority)
        for host in ("youtube-ui.l.google.com", "wide-youtube.l.google.com", "googlevideo.com",
                     "youtubei.googleapis.com", "youtubeembeddedplayer.googleapis.com"):
            self.assertIn(("DOMAIN-SUFFIX", host), priority)
        for host in ("redirector.gvt1.com", "beacons.gvt2.com", "other.l.google.com",
                     "lh3.googleusercontent.com", "maps.googleapis.com", "gemini.google.com"):
            self.assertFalse(any(r.covers(gen.Rule("DOMAIN", host)) for r in priority), host)
        self.assertIn(("DOMAIN-SUFFIX", "youtube.co.jp"), fallback)
        self.assertTrue({("IP-CIDR", "172.110.32.0/21"), ("IP-CIDR", "216.73.80.0/20"),
                         ("IP-CIDR6", "2620:120:e000::/40")} <= ips)
        for r in ips:
            self.assertIn(r.kind, ("IP-CIDR", "IP-CIDR6"))
            self.assertNotIn(ipaddress.ip_address("199.16.158.1"), ipaddress.ip_network(r.value))

    def test_manual_groups_and_multiplier_filter(self):
        groups = {}
        for s in INI:
            if s.startswith("custom_proxy_group="):
                name, *parts = s.split("=", 1)[1].split("`")
                groups[name] = parts
        self.assertEqual(groups[CLAUDE][:1], ["select"])
        self.assertEqual(len(groups[CLAUDE]), 2)
        self.assertEqual(groups[AI][:2], ["select", "[]" + CLAUDE])
        self.assertIn("[]所有-手动", groups[AI])
        pattern = groups[CLAUDE][1]
        self.assertIn(f"static={CLAUDE}, server-tag-regex={pattern}", QX)
        self.assertIn(f"static={AI}, {CLAUDE}, server-tag-regex={pattern}", QX)
        for title in ["支持AI:新加坡/马来/美国/台湾", "剩余流量 100GB", "支持 AI：美国"]:
            self.assertNotRegex(title, pattern)
        auto = {k: v for k, v in groups.items() if k.endswith("-自动")}
        self.assertEqual(len(auto), 8)
        for key, fields in {**auto, CLAUDE: groups[CLAUDE]}.items():
            if key != CLAUDE:
                self.assertEqual(fields[0], "url-test")
            region = {"所有-自动": "香港", "其他-自动": "英国", CLAUDE: "台湾"}.get(key, key[:-3])
            base = region + "04"
            self.assertRegex(base + " ISP家宽", fields[1])
            for mark in ("3x流量", "1.5X", "2倍", "倍率3", "×2", "x 3"):
                self.assertNotRegex(base + " " + mark, fields[1])
                self.assertNotRegex(mark + " " + base, fields[1])


class Generator(unittest.TestCase):
    def test_exact_suffix_and_keyword(self):
        raw = "+.foo.org\nbar.example.com\nbar.example.com\n"
        with patch.dict(gen.MIN_SOURCE, Claude=1):
            rules = gen.parse_source("Claude", raw)
        self.assertEqual(rules, {("DOMAIN-SUFFIX", "foo.org"), ("DOMAIN", "bar.example.com")})
        suffix = gen.Rule("DOMAIN-SUFFIX", "foo.org")
        self.assertTrue(suffix.covers(gen.Rule("DOMAIN", "www.foo.org")))
        self.assertFalse(suffix.covers(gen.Rule("DOMAIN", "notfoo.org")))
        self.assertFalse(gen.Rule("DOMAIN", "foo.org").covers(suffix))
        self.assertTrue(gen.domain("DOMAIN-KEYWORD", "foo").covers(suffix))

    def test_bad_feed(self):
        for value in ("", "   # error", "<html>Bad gateway</html>", "+.foo.*", "regexp:.*", "+.one.net"):
            with self.assertRaises(ValueError):
                gen.parse_source("Claude", value)
        for line in ("IP-ASN,14061", "IP-ASN,20473", "IP-ASN,42", "IP-CIDR,0.0.0.0/0",
                     "IP-CIDR,10.0.0.0/8", "IP-CIDR6,4.4.4.4/32", "IP-CIDR,4.4.4.4/32,DIRECT"):
            with self.assertRaises(ValueError):
                gen.ip_rule(line)
        with self.assertRaisesRegex(ValueError, "announced"):
            gen.parse_source("OpenAI-Voice", "# Size: 500\nIP-ASN,399358")

    def test_youtube_upstream_validation(self):
        for line in ("DOMAIN-SUFFIX,com", "DOMAIN,foo.org,DIRECT", "DOMAIN-KEYWORD,google",
                     "IP-ASN,399358", "IP-CIDR6,4.4.4.4/32", "IP-CIDR,0.0.0.0/0"):
            with self.assertRaises(ValueError):
                gen.youtube_rule(line)
        with self.assertRaisesRegex(ValueError, "announced"):
            gen.parse_source("YouTube", "# TOTAL: 200\nDOMAIN-SUFFIX,youtube")
        groups = load_groups()
        priority = groups["YouTube-Priority"]
        for line in ("DOMAIN-SUFFIX,googleapis.com", "DOMAIN-SUFFIX,claude.ai",
                     "DOMAIN,api.openai.com", "IP-CIDR,160.79.104.0/23"):
            with self.assertRaises(ValueError):
                gen.youtube_groups({gen.youtube_rule(line)}, priority, groups)
        with self.assertRaises(ValueError):
            gen.youtube_groups(set(), priority | {gen.Rule("DOMAIN-SUFFIX", "gvt1.com")}, groups)

    def test_download_failure_never_publishes(self):
        with patch("sys.argv", ["generate_rules.py"]), \
                patch.object(gen, "fetch", side_effect=TimeoutError), \
                patch.object(gen, "publish") as publish:
            with self.assertRaises(TimeoutError):
                gen.main()
            publish.assert_not_called()

    def test_classification_and_fail_closed(self):
        groups = load_groups()
        local = gen.extras(ROOT / "list")
        sources = {k: groups[k].copy() for k in gen.SOURCES}
        sources["YouTube"].update(groups["YouTube-IP"], groups["YouTube-Priority"])
        sources["AI-Other"].update(groups["Claude"])
        sources["AI-Other"].add(gen.Rule("DOMAIN", "api.anthropic.com"))
        sources["OpenAI-Voice"].add(gen.Rule("IP-ASN", "399358"))
        sources["AI-Other"].add(gen.Rule("DOMAIN-SUFFIX", "large.example.com"))
        local["Exclude"].add(gen.Rule("DOMAIN-SUFFIX", "large.example.com"))
        self.assertEqual(gen.classify(sources, local), groups)
        sources["AI-Other"].add(gen.Rule("DOMAIN-SUFFIX", "x.com"))
        with self.assertRaisesRegex(ValueError, "non-AI"):
            gen.classify(sources, local)
        sources["AI-Other"].remove(gen.Rule("DOMAIN-SUFFIX", "x.com"))
        sources["OpenAI-Voice"].add(gen.Rule("IP-CIDR", "160.79.104.1/32"))
        with self.assertRaisesRegex(ValueError, "overlaps"):
            gen.classify(sources, local)

    def test_size_guard_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a, b = Path("test/a"), Path("test/b")
            old = {a: "abc\n", b: "123\n" * 10}
            gen.publish(root, old)
            with self.assertRaisesRegex(ValueError, "abnormal"):
                gen.publish(root, {a: "def\n", b: "321\n"})
            rename = Path.replace
            def fail_second(path, dest):
                if dest == root / b:
                    raise OSError("simulated disk error")
                return rename(path, dest)
            with patch.object(Path, "replace", fail_second), self.assertRaises(OSError):
                gen.publish(root, {a: "def\n", b: "321\n" * 10})
            self.assertEqual({key: (root / key).read_text() for key in old}, old)


if __name__ == "__main__":
    unittest.main()
