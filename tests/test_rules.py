"""Offline tests. Run from the repository root with unittest discover -s tests."""
import ipaddress
import io
import os
import re
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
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
        for key in gen.PRODUCTS:
            self.assertLess(INI.index(f"ruleset={EXPECTED[key]},{BASE}clash/{key}.list"), github)

    def test_global_config_and_full_parity(self):
        policies = []
        expected_mobile = []
        all_rules = set()
        for line in INI:
            if not line.startswith("ruleset=") or ",[]" in line:
                continue
            policy, url = line[8:].split(",", 1)
            key = Path(url).stem
            self.assertEqual(url, f"{BASE}clash/{key}.list")
            self.assertEqual(policy, gen.POLICIES[key])
            self.assertIn(policy, [s.split("=", 1)[1].split(chr(96))[0]
                                   for s in INI if s.startswith("custom_proxy_group=")])
            policies.append(key)
            rows = read_rules("clash", key)
            self.assertTrue(rows)
            translated = []
            for row in rows:
                kind, value, *args = row.split(",")
                self.assertEqual(args, ["no-resolve"] if kind.startswith("IP-") else [])
                if kind.startswith("IP-CIDR"):
                    version = ipaddress.ip_network(value).version
                    self.assertEqual(kind, "IP-CIDR" if version == 4 else "IP-CIDR6")
                rule = gen.Rule(kind, value)
                self.assertFalse(gen.covered(rule, all_rules), (key, rule))
                all_rules.add(rule)
                translated.append(f"{TYPES[kind]}, {value}, {policy}")
                expected_mobile.append(f"{TYPES[kind]}, {value}, {policy.split(' ', 1)[1]}")
            self.assertEqual(read_rules("quantumultx", key), translated)
        self.assertEqual(policies, list(gen.POLICIES))
        self.assertEqual(read_rules("quantumultx", "Global"), expected_mobile)
        self.assertEqual([s for s in INI if s.startswith("ruleset=")][-2:],
                         ["ruleset=➡️ 国内,[]GEOIP,CN,no-resolve", "ruleset=🌍 国外,[]FINAL"])
        snippet = (ROOT / "quantumultx-global.conf").read_text().splitlines()
        self.assertEqual([s for s in snippet if s.startswith("https:")], [
            f"{BASE}quantumultx/Global.list, tag=全局分流, update-interval=86400, opt-parser=false, enabled=true"])
        self.assertEqual(snippet[-2:], ["geoip, cn, 国内", "final, 国外"])
        self.assertEqual({name for _, _, feeds, _ in gen.routes.ROUTES for name in feeds}, set(gen.FEEDS))
        for name, url in {**gen.SOURCES, **gen.FEEDS}.items():
            if name != "OpenAI-Voice":
                self.assertTrue(url.startswith("https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/"))

    def test_global_ip_order(self):
        routes = []
        for line in read_rules("quantumultx", "Global"):
            kind, value, policy = line.split(", ")
            if kind in ("ip-cidr", "ip6-cidr"):
                routes.append((ipaddress.ip_network(value), policy))
        for policy, samples in {
                "Claude": "160.79.104.1 2607:6bc0::1",
                "Test": "74.125.250.129 142.251.215.5",
                "流媒体": "172.110.32.8 216.73.80.1 2620:120:e000::5",
                "社交媒体": "31.13.75.1 199.16.158.1 91.108.4.8 2001:b28:f23c::1",
                "Google": "74.125.100.5 173.194.1.1",
                "Apple": "17.1.1.1 2620:149::1",
                "Game": "155.133.224.5",
                "国内": "223.5.5.5",
                "国外": "142.171.133.1"}.items():
            for host in samples.split():
                address = ipaddress.ip_address(host)
                self.assertEqual(next((p for net, p in routes if address in net), None), policy, host)

    def test_lan_precedes_public_rules_on_both_clients(self):
        ini = [s for s in INI if s.startswith("ruleset=")]
        qx = [s for _, s in gen.lines((ROOT / "quantumultx-global.conf").read_text())]
        local = qx[qx.index("[filter_local]") + 1:]
        direct = []
        for kind, value in gen.routes.LAN:
            suffix = ",no-resolve" if kind.startswith("IP-") else ""
            direct.append(f"ruleset=DIRECT,[]{kind},{value}{suffix}")
        self.assertEqual(ini[:len(direct)], direct)
        self.assertEqual([s for s in ini if s.startswith("ruleset=DIRECT,")], direct)
        self.assertEqual(local, [f"{TYPES[k]}, {v}, direct" for k, v in gen.routes.LAN]
                         + ["geoip, cn, 国内", "final, 国外"])
        for kind, value in gen.routes.LAN:
            if kind.startswith("IP-"):
                self.assertTrue(ipaddress.ip_network(value).is_private, value)

    def test_business_routes(self):
        # Read the actual ordered data. The parity test checks every QX entry
        # against the corresponding INI rule, including its position.
        routes = []
        for s in INI:
            if s.startswith("ruleset=") and ",[]" not in s:
                policy, url = s[8:].split(",", 1)
                for row in read_rules("clash", Path(url).stem):
                    if row.startswith("DOMAIN"):
                        routes.append((gen.Rule(*row.split(",")), policy))
        for policy, hosts in {"🗣️ 社交媒体": "x.com api.x.com twitter.com pbs.twimg.com t.me "
                                             "web.telegram.org www.tiktok.com www.instagram.com "
                                             "www.facebook.com web.whatsapp.com",
                              "📈 嘉信盈透": "schwab.com schwab.com.cn ibkr.com interactivebrokers.com.hk",
                              "👌 Crypto": "okx.com bybit.com bybit-exchange.github.io tronlink.org",
                              "🌍 国外": "github.com raw.githubusercontent.com pages.github.io "
                                         "productionresultssa0.blob.core.windows.net "
                                         "productionresultssa19.blob.core.windows.net",
                              "🕹️ Game": "xbox.com store.steampowered.com steamcommunity.com "
                                         "epicgames.com ea.com battle.net ubisoft.com sony.com nintendo.com",
                              "🎞️ Emby": "emby1.69yun69.com makima.online",
                              "🍎 Apple": "www.apple.com.cn apple.com icloud.com",
                              "➡️ 国内": "open.spotify.com www.baidu.com bilibili.com douyin.com "
                                        "qq.com abc.example.cn mirrors.ustc.edu.cn",
                              "🔍 Google": "maps.googleapis.com fonts.gstatic.com accounts.google.com "
                                          "drive.google.com lh3.googleusercontent.com lh3.ggpht.com redirector.gvt1.com "
                                          "redirector.offline-maps.gvt1.com beacons.gvt2.com",
                              "⏱️ Test": "speed.cloudflare.com speedtest.net fast.com ip-api.com other.l.google.com "
                                          "test.ustc.edu.cn test6.ustc.edu.cn",
                              "Ⓜ️ Microsoft": "www.bing.com office.com microsoft.com login.microsoftonline.com "
                                              "unrelated.blob.core.windows.net",
                              None: "notbaidu.example unrelated.workers.dev",
                              "🎬 流媒体": "www.youtube.com music.youtube.com www.youtube.co.jp youtu.be "
                                          "www.youtube-nocookie.com i.ytimg.com yt3.googleusercontent.com "
                                          "yt3.ggpht.com rr1---sn-test.googlevideo.com video.google.com "
                                          "youtube-ui.l.google.com wide-youtube.l.google.com "
                                          "youtube.googleapis.com youtubei.googleapis.com jnn-pa.googleapis.com "
                                          "youtubeembeddedplayer.googleapis.com youtubeanalytics.googleapis.com "
                                          "youtubereporting.googleapis.com netflix.com disneyplus.com hbo.com",
                              CLAUDE: "api.anthropic.com challenges.cloudflare.com",
                              AI: "api.githubcopilot.com copilot.github.com grok.x.com grok.com gemini.google.com "
                                  "meta.ai copilot.microsoft.com api.x.ai cursor.com perplexity.ai "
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
        self.assertEqual(refs, [f"ruleset={MEDIA},{BASE}clash/{k}.list"
                                for k in ("YouTube-Priority", "YouTube", "YouTube-IP")])
        for key, line in zip(YOUTUBE, remote):
            self.assertEqual(line.split(", "), [f"{BASE}quantumultx/{key}.list", f"tag={key}",
                             f"force-policy={MEDIA}", "update-interval=86400",
                             "opt-parser=false", "enabled=true"])
        check = next(i for i, s in enumerate(INI) if s.endswith("/Test.list"))
        voice = next(i for i, s in enumerate(INI) if s.endswith("/OpenAI-Voice.list"))
        google = next(i for i, s in enumerate(INI) if s.endswith("/Google.list"))
        self.assertLess(INI.index(refs[0]), check)
        google_ip = next(i for i, s in enumerate(INI) if s.endswith("/Google-IP.list"))
        self.assertIn(refs[2], INI[voice + 1:google_ip])
        self.assertGreater(INI.index(refs[1]), google)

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
        for key in (MEDIA, "🔍 Google", "🗣️ 社交媒体", "🌍 国外"):
            first = "所有-自动" if key == "🌍 国外" else "🌍 国外"
            self.assertEqual(groups[key][:2], ["select", "[]" + first])
            self.assertIn("[]DIRECT", groups[key])
            self.assertIn("[]所有-手动", groups[key])
        self.assertEqual(groups["➡️ 国内"][:2], ["select", "[]DIRECT"])
        pattern = groups[CLAUDE][1]
        self.assertIn(f"static={CLAUDE}, server-tag-regex={pattern}", QX)
        self.assertIn(f"static={AI}, {CLAUDE}, server-tag-regex={pattern}", QX)
        manual = groups["所有-手动"][1]
        self.assertIn(f"static={MEDIA}, direct, server-tag-regex={manual}", QX_YOUTUBE)
        self.assertRegex("香港 2倍", manual)
        for key, fields in groups.items():
            if fields[1].startswith("[]"):
                continue
            for notice in ("支持AI:新加坡/马来/美国/台湾", "剩余流量 100GB", "支持 AI：美国",
                           "香港 官网", "流量剩余 8GB", "日本 下次重置", "套餐到期"):
                self.assertNotRegex(notice, fields[1], key)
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
    def test_github_storage_regex_is_limited_to_known_hosts(self):
        pattern = r"DOMAIN-REGEX,^productionresultssa\d+\.blob\.core\.windows\.net$"
        with patch.dict(gen.routes.MINIMUM, github=1, microsoft=1):
            self.assertEqual(gen.classical("github", pattern),
                             {("DOMAIN", f"productionresultssa{i}.blob.core.windows.net")
                              for i in range(20)})
            self.assertEqual(gen.classical("microsoft", "DOMAIN-SUFFIX,windows.net\n" + pattern),
                             {("DOMAIN-SUFFIX", "windows.net")})

    def test_new_regex_skipped_without_broadening_other_rules(self):
        data = ("DOMAIN,first.example.org\n"
                r"DOMAIN-REGEX,^other\d{1,3}\.blob\.core\.windows\.net$" "\n"
                "DOMAIN-REGEX,^.*%0A::error::example\nDOMAIN-SUFFIX,last.example.org")
        out = io.StringIO()
        with patch.dict(gen.routes.MINIMUM, github=2), patch.dict(os.environ, GITHUB_ACTIONS="true"), \
                redirect_stdout(out):
            self.assertEqual(gen.classical("github", data),
                             {("DOMAIN", "first.example.org"), ("DOMAIN-SUFFIX", "last.example.org")})
        self.assertEqual(len(out.getvalue().splitlines()), 1)
        self.assertIn("::warning ", out.getvalue())
        self.assertIn("github: skipped 2", out.getvalue())
        self.assertIn(r"line 2: ^other\d{1,3}", out.getvalue())
        self.assertIn("%250A", out.getvalue())

    def test_skipped_regex_counts_only_as_input(self):
        data = "# TOTAL: 2\nDOMAIN-SUFFIX,youtube.com\nDOMAIN-REGEX,^.*$"
        err = io.StringIO()
        with patch.dict(gen.MIN_SOURCE, YouTube=1, Claude=1), \
                patch.dict(os.environ, GITHUB_ACTIONS="false"), redirect_stderr(err):
            self.assertEqual(gen.parse_source("YouTube", data), {("DOMAIN-SUFFIX", "youtube.com")})
            self.assertEqual(gen.parse_source("Claude", "regexp:^.*$\n+.claude.ai"),
                             {("DOMAIN-SUFFIX", "claude.ai")})
            with self.assertRaisesRegex(ValueError, "announced"):
                gen.parse_source("YouTube", data.replace("TOTAL: 2", "TOTAL: 3"))
            with self.assertRaisesRegex(ValueError, "size"):
                gen.parse_source("Claude", "regexp:^.*$")
            with self.assertRaisesRegex(ValueError, "size"):
                gen.classical("github", "DOMAIN,github.com\nDOMAIN-REGEX,^.*$")
        self.assertIn("YouTube: skipped 1", err.getvalue())
        self.assertIn("Claude: skipped 1", err.getvalue())

    def test_wrong_source_and_empty_patterns_still_fail(self):
        with patch.dict(gen.routes.MINIMUM, {"google": 1, "ip/telegram": 1}):
            with self.assertRaisesRegex(ValueError, "empty domain regex"):
                gen.classical("google", "DOMAIN,google.com\nDOMAIN-REGEX,")
            with self.assertRaisesRegex(ValueError, "expected network"):
                gen.classical("ip/telegram", "IP-CIDR,1.1.1.0/24\nDOMAIN-REGEX,^.*$")
            with self.assertRaisesRegex(ValueError, "unexpected rule"):
                gen.classical("Check", "DOMAIN,example.com\nDOMAIN-REGEX,^.*$", local=True)
            with self.assertRaises(ValueError):
                gen.parse_source("OpenAI-Voice", "DOMAIN-REGEX,^.*$")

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

    def test_classical_conversion(self):
        with patch.dict(gen.routes.MINIMUM, {"ip/telegram": 1, "disney": 1, "google": 1}):
            self.assertEqual(gen.classical("ip/telegram", "IP-CIDR,2001:b28:f23c::/48"),
                             {("IP-CIDR6", "2001:b28:f23c::/48")})
            self.assertEqual(gen.classical("Check", "IP-CIDR,74.125.250.129/24,no-resolve", local=True),
                             {("IP-CIDR", "74.125.250.0/24")})
            self.assertEqual(gen.classical("google", "DOMAIN,foo.google.com\nDOMAIN-SUFFIX,google"),
                             {("DOMAIN", "foo.google.com"), ("DOMAIN-SUFFIX", "google")})
            self.assertEqual(len(gen.classical("disney", r"DOMAIN-REGEX,^hses[1-7]?\.akamaized\.net$")), 8)
            for bad in ("", "DOMAIN-SUFFIX,com", "DOMAIN,abc.com,direct", "DOMAIN-KEYWORD,google",
                        "IP-CIDR,10.0.0.0/8", "DOMAIN-SUFFIX,amazonaws.com",
                        "IP-ASN,399358", "not-a-rule"):
                with self.assertRaises(ValueError, msg=bad):
                    gen.classical("google", bad)
            for bad in ("DOMAIN,example.org", "IP-CIDR,10.0.0.0/8", "IP-CIDR6,1.1.1.0/24",
                        "IP-CIDR,0.0.0.0/0", "IP-CIDR,1.1.1.1/24", "IP-CIDR,1.1.1.0/24,DIRECT"):
                with self.assertRaises(ValueError, msg=bad):
                    gen.classical("ip/telegram", bad)
        with self.assertRaisesRegex(ValueError, "size"):
            gen.classical("apple", "DOMAIN-SUFFIX,apple.com")

    def test_protected_networks(self):
        groups = {key: set() for key in gen.POLICIES}
        groups["Claude-IP"].add(gen.Rule("IP-CIDR", "160.79.104.0/23"))
        groups["Social-IP"].add(gen.Rule("IP-CIDR", "160.79.104.0/24"))
        with self.assertRaisesRegex(ValueError, "network overlap"):
            gen.check_networks(groups)

    def test_bad_feed(self):
        for value in ("", "   # error", "<html>Bad gateway</html>", "+.foo.*", "regexp:", "+.one.net"):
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
