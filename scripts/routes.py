"""Shared policy order and data sources. Earlier groups win on both clients."""
CLAUDE, AI, MEDIA = "🟠 Claude", "✨ AI", "🎬 流媒体"
FOREIGN, DOMESTIC = "🌍 国外", "➡️ 国内"
# Keep local destinations independent of the user's domestic/foreign selectors.
# Only these fixed rules may bypass the public network validation in the feeds.
LAN = (
    ("DOMAIN-SUFFIX", "localhost"), ("DOMAIN-SUFFIX", "local"),
    ("DOMAIN-SUFFIX", "lan"), ("DOMAIN-SUFFIX", "home.arpa"),
    ("IP-CIDR", "10.0.0.0/8"), ("IP-CIDR", "127.0.0.0/8"),
    ("IP-CIDR", "169.254.0.0/16"), ("IP-CIDR", "172.16.0.0/12"),
    ("IP-CIDR", "192.168.0.0/16"), ("IP-CIDR6", "::1/128"),
    ("IP-CIDR6", "fc00::/7"), ("IP-CIDR6", "fe80::/10"),
)
# Key, Clash policy, MetaCubeX geosite names (ip/ uses geoip), local list stems.
# An empty source tuple on both sides denotes a separately validated AI/YouTube group.
ROUTES = [
    ("YouTube-Priority", MEDIA, (), ()),
    ("Claude", CLAUDE, (), ()),
    ("OpenAI", AI, (), ()),
    ("Gemini", AI, (), ()),
    ("AI-Other", AI, (), ()),
    ("Test", "⏱️ Test", ("category-speedtest",), ("Check",)),
    ("Stock", "📈 嘉信盈透", ("schwab", "ibkr"), ("stock",)),
    ("Crypto", "👌 Crypto", ("okx", "bybit"), ("Bybit", "xnb")),
    ("Emby", "🎞️ Emby", ("category-emby",), ("Emby",)),
    ("GitHub", FOREIGN, ("github",), ()),
    ("Social", "🗣️ 社交媒体", ("tiktok", "telegram", "twitter", "whatsapp", "meta"), ()),
    ("Game", "🕹️ Game", ("steam", "epicgames", "ea", "activision-blizzard",
                         "ubisoft", "sony", "nintendo", "xbox"), ()),
    ("Streaming", MEDIA, ("disney", "netflix", "hbo"), ()),
    ("Spotify", DOMESTIC, ("spotify",), ()),
    ("Apple", "🍎 Apple", ("apple",), ()),
    ("Microsoft", "Ⓜ️ Microsoft", ("microsoft",), ()),
    ("Google", "🔍 Google", ("google",), ()),
    ("YouTube", MEDIA, (), ()),
    ("Claude-IP", CLAUDE, (), ()),
    ("OpenAI-Voice", AI, (), ()),
    ("YouTube-IP", MEDIA, (), ()),
    ("Test-IP", "⏱️ Test", (), ("Check",)),
    ("Social-IP", "🗣️ 社交媒体", ("ip/telegram", "ip/twitter", "ip/facebook"), ()),
    ("Streaming-IP", MEDIA, ("ip/netflix",), ()),
    ("Apple-IP", "🍎 Apple", (), ("Apple-IP",)),
    ("Google-IP", "🔍 Google", (), ("Google-IP",)),
    ("Game-IP", "🕹️ Game", (), ("Game-IP",)),
    ("Proxy", FOREIGN, (), ("Proxy",)),
    ("Direct", DOMESTIC, (), ("Direct",)),
    ("China", DOMESTIC, ("geolocation-cn",), ()),
]
# Individual lower bounds guard against partial downloads inside merged groups.
MINIMUM = {
    "category-speedtest": 180, "schwab": 5, "ibkr": 12, "okx": 5, "bybit": 12,
    "category-emby": 40, "github": 35, "tiktok": 22, "telegram": 12,
    "twitter": 12, "whatsapp": 6, "meta": 300, "steam": 32, "epicgames": 18,
    "ea": 90, "activision-blizzard": 30, "ubisoft": 15, "sony": 70, "nintendo": 70,
    "xbox": 22, "disney": 120, "netflix": 16, "hbo": 36, "spotify": 16,
    "apple": 1000, "microsoft": 420, "google": 550, "geolocation-cn": 5000,
    "ip/telegram": 7, "ip/twitter": 12, "ip/facebook": 75, "ip/netflix": 70,
}
# Single-label suffixes are only accepted for reviewed brand TLDs.
TLDS = {
    "apple": "apple",
    "microsoft": "azure bing hotmail microsoft office skype windows xbox",
    "google": "android chrome dclk gbiz gle gmail goog google guge hangout nexus "
              "xn--flw351e xn--qcka1pmc youtube",
    "sony": "playstation sony", "xbox": "xbox", "hbo": "hbo",
    "geolocation-cn": "alibaba alipay anquan baidu citic icbc shouji sina sohu taobao tmall "
                      "unicom weibo xn--8y0a063a xn--9krt00a xn--fiq64b yun cn",
}
# The GitHub and Microsoft feeds share a GitHub Actions storage regex.
# Keep the previously published 0–19 hosts exact. Other Azure tenants and new
# numbers still match Microsoft's windows.net suffix.
GITHUB_STORAGE = r"^productionresultssa\d+\.blob\.core\.windows\.net$"
EXPAND = {
    ("github", GITHUB_STORAGE):
        [f"productionresultssa{i}.blob.core.windows.net" for i in range(20)],
    ("disney", r"^hses[1-7]?\.akamaized\.net$"):
        [f"hses{i}.akamaized.net" for i in ["", *range(1, 8)]],
    ("epicgames", r"^epicgames-download\d\.akamaized\.net$"):
        [f"epicgames-download{i}.akamaized.net" for i in range(10)],
}
# Reviewed patterns only. Some are redundant with existing suffixes. Never turn
# expressions on shared hosting into broad suffixes or unanchored keywords.
SKIP = {
    "microsoft": {GITHUB_STORAGE},
    "category-speedtest": {r"^speed\.(coe|open)\.ad\.[a-z]{2,6}\.prod\.hosts\.ooklaserver\.net$"},
    "google": {r"^r+[0-9]+(---|\.)sn-(2x3|ni5|j5o)\w{5}\.googlevideo\.com$",
               r"^r+[0-9]+(---|\.)sn-(2x3|ni5|j5o)\w{5}\.xn--ngstr-lra8j\.com$"},
    "epicgames": {r"^cdn\d-epicgames-\d+\.file\.myqcloud\.com$",
                  r"^epicgames-download\d-\d+\.file\.myqcloud\.com$"},
    "netflix": {r"(^|\.)apiproxy-device-prod-nlb-.+\.amazonaws\.com$",
                r"(^|\.)apiproxy-website-nlb-prod-.+\.amazonaws\.com$",
                r"(^|\.)dualstack\.apiproxy-.+\.amazonaws\.com$",
                r"(^|\.)dualstack\.ichnaea-web-.+\.amazonaws\.com$"},
    "geolocation-cn": {r".+\.awsdns-cn-[0-9][0-9]\.(biz|com|net|top)$",
                       r".+\.awsdns-cn-[0-9][a-e0-9]\.cn$", r"^.+-mihayo\.akamaized\.net$"},
}
