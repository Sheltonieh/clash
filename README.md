# OpenClash 与 Quantumult X 分流配置

[OpenClash 全局配置](clash-all-global.ini) · [Quantumult X 全局片段](quantumultx-global.conf) · [Quantumult X AI 片段](quantumultx-ai.conf) · [Quantumult X YouTube 片段](quantumultx-youtube.conf) · [更新记录](https://github.com/Sheltonieh/clash/actions/workflows/update-rules.yml) · [原 OpenClash 配置视频](https://www.youtube.com/watch?v=S2l_0g4EOHk&t=2s)

## 全局分流顺序

两端共用[策略顺序和上游映射](scripts/routes.py)。生成器从 [MetaCubeX 域名清单](https://github.com/MetaCubeX/meta-rules-dat/tree/meta/geo/geosite/classical) 和 [IP 清单](https://github.com/MetaCubeX/meta-rules-dat/tree/meta/geo/geoip/classical) 拉取业务规则，合并本地补充，并按域名边界去重。更早的专用主机可以和后续的大范围后缀并存。

| 先后 | 策略 | 处理方式 |
|---|---|---|
| 0 | 局域网直连 | `localhost`、`.local`、`.lan`、`.home.arpa` 及常用 IPv4、IPv6 内网地址固定直连。OpenClash 写入 INI，圈 X 放在全局片段的 `[filter_local]` |
| 1 | 流媒体、Claude、AI | YouTube 专用主机在 Test 之前。Gemini、Grok、Meta AI、Copilot 先于 Google、X、Meta、GitHub 和 Microsoft |
| 2 | Test、嘉信盈透、Crypto、Emby | `fast.com` 用于测速，`bybit-exchange.github.io` 走 Crypto，券商的国内域名先于 `.cn` |
| 3 | 国外、社交媒体、Game、流媒体、国内 | GitHub 走国外，X、Telegram、TikTok、WhatsApp、Meta 社交服务走社交媒体。Xbox、Steam 等走 Game，Disney、Netflix、HBO 走流媒体，Spotify 走国内 |
| 4 | Apple、Microsoft、Google、流媒体 | 通用服务后匹配。Google 清单剔除了 YouTube 地区站点，由剩余的 YouTube 清单接管 |
| 5 | 专用 IP | Claude 和 ChatGPT 语音优先。YouTube、测速、社交、流媒体、Apple、Google、游戏按序匹配，测速的 `74.125.250.0/24` 优先于 Google 的 `74.125.0.0/16` |
| 6 | 国外、国内、最终兜底 | 本地 Proxy、Direct 先于 `geolocation-cn` 和 `.cn`。已知的中国 IP 走国内，其余走国外。两端使用各自的 GeoIP 数据库 |

[Check](list/Check.list)、[stock](list/stock.list)、[Bybit](list/Bybit.list)、[xnb](list/xnb.list)、[Emby](list/Emby.list)、[Proxy](list/Proxy.list)、[Direct](list/Direct.list) 保留自定义规则。Telegram、Twitter、Facebook、Netflix 的 IP 使用 MetaCubeX。Apple、Steam、暴雪、Google 和 YouTube 的专用地址在 `list/*-IP.list` 维护。没有引入覆盖大量云租户的 Google、AWS 网段，也没有沿用旧的进程名、宽泛品牌关键词和第三方 ASN。ChatGPT Voice 继续使用 Sukka，Claude 使用本地网段和 AS399358。

测速规则只接管中科大的 `test.ustc.edu.cn` 和 `test6.ustc.edu.cn` 及其子域，镜像站走国内。使用 Cloudflare Workers 搭建的测速站如需走 Test，请在 [Check](list/Check.list) 中逐个添加主机。百度按已收录的域名和后缀匹配，避免将名字中碰巧含有 `baidu` 的网站送入国内策略。

精确域名、后缀、IPv4、IPv6 按各端格式输出。两端无法等价表示所有正则。Disney 和 Epic 的有限主机模式会展开成精确域名。GitHub Actions 存储沿用此前上游列出的 `productionresultssa0` 到 `productionresultssa19` 共 20 个 `.blob.core.windows.net` 主机，走国外。其他编号和普通 Azure 存储主机仍由后面的 Microsoft 规则接管。

上游域名清单新增未审核的正则时，生成器跳过该行，继续处理其他规则。两端都不会直接执行未知正则，也不会把共享 CDN 整体分给单个服务。仅由这条正则覆盖的主机会按后续规则分流。可在 Actions 运行页查看 `Skipped upstream domain regex` 警告，每个来源显示跳过的总数和最多三条带行号的示例。审核后可在 [routes.py](scripts/routes.py) 的 `EXPAND` 中列出精确主机，或在 `SKIP` 中登记确认可忽略的表达式。

## 选择出口

- **🌍 国外** 在 OpenClash 首选 `所有-自动`。`🔍 Google`、`🗣️ 社交媒体`、`🎬 流媒体` 首选 `🌍 国外`。切换国外组即可一起换线，也可以给其中一组单独选节点。国内、Test 等组仍首选 `DIRECT`。
- **🟠 Claude** 手动固定一个支持 UDP、出口稳定的节点。节点故障时手动更换。候选列表按名称排除倍率标识和常见订阅提示，无法仅凭名称判断 UDP 支持与真实出口。
- **✨ AI** 共享 ChatGPT、Gemini、Grok、Perplexity、Cursor、Copilot 等服务。首选项为 `🟠 Claude`，也可独立手选节点。切换其他 AI 不影响 Claude。若选了共用，切换 Claude 时两组会一起变化。
- **🎬 流媒体** 接收 YouTube 域名和 IP 流量。两端各自选择流媒体节点，手机已有同名策略时可以直接复用。
- 两台设备各自保存选择。更新后检查面板，尤其是旧配置可能保留 `DIRECT`。要共用出口，请两端手动选定同一条稳定线路并核实出口 IP。

| 原生规则 | 策略 | 数据来源 |
| --- | --- | --- |
| [Claude](rules/clash/Claude.list) · [QX](rules/quantumultx/Claude.list) | 🟠 Claude | [Anthropic](https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/anthropic.list) 和登录验证 |
| [OpenAI](rules/clash/OpenAI.list) · [QX](rules/quantumultx/OpenAI.list) | ✨ AI | [OpenAI](https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/openai.list) 和认证、支付主机 |
| [Gemini](rules/clash/Gemini.list) · [QX](rules/quantumultx/Gemini.list) | ✨ AI | [Google DeepMind](https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/google-deepmind.list)、AI Studio、NotebookLM |
| [AI-Other](rules/clash/AI-Other.list) · [QX](rules/quantumultx/AI-Other.list) | ✨ AI | [综合 AI](https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/category-ai-!cn.list) 去除前面已覆盖的条件，再合并补充项 |
| [Claude-IP](rules/clash/Claude-IP.list) · [QX](rules/quantumultx/Claude-IP.list) | 🟠 Claude | [Anthropic 入站地址](https://platform.claude.com/docs/en/api/ip-addresses#inbound-ip-addresses) 和 AS399358 |
| [OpenAI-Voice](rules/clash/OpenAI-Voice.list) · [QX](rules/quantumultx/OpenAI-Voice.list) | ✨ AI | [Sukka AI IP](https://ruleset.skk.moe/Clash/ip/ai.txt) 拆出 Anthropic ASN 后的语音网段 |
| [YouTube-Priority](rules/clash/YouTube-Priority.list) · [QX](rules/quantumultx/YouTube-Priority.list) | 🎬 流媒体 | [本地优先域名](list/YouTube-Priority.list) |
| [YouTube-IP](rules/clash/YouTube-IP.list) · [QX](rules/quantumultx/YouTube-IP.list) | 🎬 流媒体 | [本地 IPv4、IPv6 网段](list/YouTube-IP.list) |
| [YouTube](rules/clash/YouTube.list) · [QX](rules/quantumultx/YouTube.list) | 🎬 流媒体 | [MetaCubeX YouTube](https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/classical/youtube.list) 中其余专用域名 |

## OpenClash

1. 在支持 Subconverter 的订阅转换配置中使用[全局 INI 的原始地址](https://raw.githubusercontent.com/Sheltonieh/clash/refs/heads/main/clash-all-global.ini)，重新生成订阅并加载到 Mihomo 内核。旧版 INI 已移除，迁移时请更换地址，并检查未命中规则的流量是否按预期走国外。
2. 在面板确认 `🟠 Claude` 仅列出具体节点，`所有-自动` 有可用节点。若筛选后为空，请检查订阅名称和转换器的空组处理，避免回落到直连。自动组排除倍率和常见订阅提示，手动组保留倍率节点。地区组额外排除独立的 `AI` 标记，`其他-自动` 收录未匹配六个地区的候选节点。
3. 更新上游后需要重新转换订阅才能获得新规则。建议客户端也每日更新。检查最终 YAML 中 AI 规则位于 GitHub、Twitter、Microsoft、Google 等通用规则之前，IPv6 与 ASN 均存在。

[Subconverter v0.9.0](https://github.com/tindy2013/subconverter/blob/v0.9.0/src/generator/config/ruleconvert.cpp) 会跳过外部清单里的 `IP-ASN`。INI 额外内联了 `[]IP-ASN,399358,no-resolve`，用该版本转换后只保留一条。支持外部 ASN 的其他转换器可能保留两条同策略规则。ASN 判断依赖内核的 ASN 数据库。[Mihomo 的 no-resolve](https://wiki.metacubex.one/config/rules/#no-resolve) 避免专为 IP 规则触发 DNS 解析，目的 IP 已知时仍可命中。

### YouTube 分流

全局 INI 先匹配 [YouTube 专用域名](list/YouTube-Priority.list)，包括网页、音乐、嵌入播放器、视频 CDN、头像、API 和 `youtube-ui.l.google.com` 等主机。AI 的 IP 规则之后、Google 的 IP 规则之前，另将两个 IPv4 和一个 IPv6 的 YouTube 网段交给 `🎬 流媒体`。这些 IP 规则使用 `no-resolve`。

地区站点等剩余域名放在 Google 之后，共享的 `gvt1.com`、`gvt2.com`、`ggpht.com` 和 `ggpht.cn` 归 Google。专用头像主机 `yt3.ggpht.com` 在第一组优先命中。其他 `l.google.com` 主机仍走 Test。共享的 Google 登录主机、通用 API 和缺少域名的共享 IP 无法仅靠规则区分请求来自哪个应用。

两端由同一次构建生成三份清单。`199.16.158.0/24` 属于 [Twitter 地址段](https://ipregistry.co/AS13414/199.16.156.0/22)，走社交媒体。

## iPhone · Quantumult X

### 使用完整分流

1. 备份配置，打开[全局合并片段](quantumultx-global.conf)。将资源行加到现有 `[filter_remote]`，放在需要优先的设备专用规则之后。保留节点、DNS、脚本、重写和 MITM。有 `FILTER_LAN` 或其他局域网直连规则时，只在 `[filter_local]` 补齐缺失项。把国内、国外兜底放在末尾，只留一条 `final`。更新远程清单不会修改这些本地设置。
2. 确保 `[policy]` 已有 14 个不带图标的名称，即 `Claude`、`AI`、`Test`、`嘉信盈透`、`Crypto`、`Emby`、`国外`、`社交媒体`、`Game`、`流媒体`、`国内`、`Apple`、`Microsoft`、`Google`。Claude 使用手动节点，AI 可把 Claude 作为首选。国内和 Test 可将 direct 设为首选。
3. 停用重复的旧业务订阅，更新[全局原生资源](https://raw.githubusercontent.com/Sheltonieh/clash/refs/heads/main/rules/quantumultx/Global.list)。这份资源已经包含 AI 和 YouTube。不要对它设置 `force-policy`，否则会覆盖清单里的多组策略。规则和顺序每 86400 秒一起更新。新增策略组或更名时需同步修改手机的 `[policy]`。
4. 设备专用规则和本地优先规则仍可能改变实际命中。检查连接记录，确认 Google Voice、广告拦截等例外符合需要。公开仓库只生成共用片段和分流资源，不管理手机的节点和私有设置。配置字段见 [Quantumult X 官方示例](https://github.com/crossutility/Quantumult-X/blob/master/sample.conf)。

下面两个片段用于只订阅部分业务的场景。它们保留带图标的策略名称，不要与全局资源重复添加。

### 只新增 YouTube

备份手机配置，打开 [YouTube 合并片段原文](https://raw.githubusercontent.com/Sheltonieh/clash/refs/heads/main/quantumultx-youtube.conf)。已有 `🎬 流媒体` 策略时跳过 `[policy]`，否则将片段中的 `static` 行加入现有 `[policy]`，手动选好流媒体出口。保留原有 AI、节点、重写、脚本和 MITM 设置。

将三条 URL **分别放到** `[filter_remote]` 的对应位置。每条均使用原生格式、绑定 `🎬 流媒体`，每天更新一次。

| 资源 | 放置位置 | 用途 |
| --- | --- | --- |
| `YouTube-Priority` | Test、Google 和其他宽泛资源之前 | 视频播放、封面、头像、API 和嵌入播放器 |
| `YouTube-IP` | AI 和 OpenAI-Voice 之后、Google 之前 | 直接连接 YouTube 网段的流量 |
| `YouTube` | Google、Test 之后，通用代理和兜底之前 | 地区站点和其他专用域名 |

停用重复的旧 YouTube 资源，手动更新这三份资源。用连接日志核对 `youtubei.googleapis.com`、`youtube-ui.l.google.com`、`*.googlevideo.com` 进入流媒体，`maps.googleapis.com` 和 `redirector.gvt1.com` 仍走 Google，`gemini.google.com` 仍走 AI。片段不替换手机已有的 Google、Test 分流。缺少对应资源，或本地规则、插入资源、分流优化改变优先级时，实际结果可能不同。

### 添加 AI

1. 备份原配置。打开[片段原文](https://raw.githubusercontent.com/Sheltonieh/clash/refs/heads/main/quantumultx-ai.conf)，把 `[policy]` 下的两行和 `[filter_remote]` 下的六行分别合并进原有同名区段。没有该区段时才复制标题。保留原有节点、DNS、重写、脚本和 MITM 设置。
2. 删除或停用与这六份资源重叠的旧 AI 引用，同名策略只留一份。把六行放到宽泛业务资源之前，检查本地分流、插入资源和分流优化是否改变优先级。片段不提供非 AI 策略，普通流量仍由手机原配置处理。
3. 更新资源并核对六个标签和绑定策略。每份资源每 86400 秒更新，`opt-parser=false`，不需要第三方解析器。若客户端没有同时列出嵌套策略和正则筛选的节点，可把 `✨ AI` 行的 `server-tag-regex=...` 换为实际节点名称，保留第一项 `🟠 Claude`。
4. 按[官方示例](https://github.com/crossutility/Quantumult-X/blob/master/sample.conf)使用 `host`、`host-suffix`、`host-keyword`、`ip-cidr`、`ip6-cidr` 和 `ip-asn`。QX 清单没有附加 Clash 的 `no-resolve`。检查客户端是否支持 ASN、节点是否启用 UDP 转发、`udp_whitelist` 是否包含 3478、`udp_drop_list` 是否拦截 STUN。IPv6 还取决于网络、节点与 DNS 的 `no-ipv6` 设置。

## 验证登录和语音

- Claude、Claude Code 与 API 应走 `🟠 Claude`。共享的 `hcaptcha.com` 及子域和精确主机 `challenges.cloudflare.com` 也走该组，会影响其他网站的同一验证请求。若 ChatGPT 验证反复出现，可先让两组共用同一出口排查。WorkOS、Stripe 等只匹配列出的主机。
- [ChatGPT Voice](https://help.openai.com/en/articles/9247338-network-recommendations-for-chatgpt-errors-on-web-and-apps) 优先 UDP 3478，可回退 TCP 443。分别在家庭 Wi-Fi 和手机蜂窝网络发起语音，查看连接日志中的目标 IP、协议、策略及实际节点，核对 [OpenAI 语音地址](https://openai.com/chatgpt-voice.json)。网段规则不限制端口。
- Claude 使用官方公布的客户端访问网段与 ASN，暂未取得单独的完整语音 IP 清单。实际通话还需检查 UDP 和直连 IP 日志。内核命中规则不能保证代理链路可转发音频。
- `grok.x.com` 进入 AI，`x.com` 留给社交媒体。同一主机上的不同 URL 路径无法仅凭域名分开。

## 日常维护

YouTube 补充域名写入 [YouTube-Priority.list](list/YouTube-Priority.list)，仅使用专用的完整域名或后缀。生成器会合并本地专用 IP，去掉已由优先清单覆盖的重复项，并检查 AI 交叉匹配。不要把 `gvt1.com` 等共享后缀或关键词放入优先清单。

AI 补充规则编辑 [Claude-Extra.list](list/Claude-Extra.list) 和 [AI-Extra.list](list/AI-Extra.list)。后者按 `[OpenAI]`、`[Gemini]`、`[AI-Other]` 分类。精确主机写 `DOMAIN,api.example.org`，包含根域及子域写 `DOMAIN-SUFFIX,example.org`，谨慎使用 `DOMAIN-KEYWORD`。MetaCubeX 的普通行按精确主机解析，`+.` 表示根域和所有子域。

希望某个上游服务改由后续规则接管时，在 `[Exclude]` 下添加完整覆盖它的规则。例如 `DOMAIN-SUFFIX,huggingface.co`。其他下载后缀需分别列出。排除项只作用于上游域名，本地补充仍生效。若只想从宽后缀中排除单个子域，需先排除宽后缀再补回所需的具体主机。关键服务受测试保护，调整其归属需同步更新测试。

Claude 的 IP 段在本地按官方 **Inbound** 部分维护，不抓取易变的网页，也不加入 Anthropic 访问外部系统的 Outbound 地址。若官方变更，更新本地 CIDR 和对应测试。ASN 变化还需复核 INI 内联规则及脚本白名单。

### 每日同步和故障处理

[GitHub Actions](.github/workflows/update-rules.yml) 每天计划在台北时间 04:17 执行，实际开始时间可能有延迟。修改补充文件、生成器、测试、配置或工作流并推送至 `main` 也会触发。在 Actions → Update OpenClash and Quantumult X rules → Run workflow 选择 `main` 可手动重试。

#### 未知正则提醒

生成器将未审核的正则写入运行器临时目录。每轮同步结束时，[通知脚本](scripts/notify_regex.py)把首次发现的正则合并为一张 [GitHub Issue](https://github.com/Sheltonieh/clash/issues)，提及仓库所有者，并附上来源、行号和运行链接。是否收到邮件取决于个人的 [GitHub 通知设置](https://github.com/settings/notifications)。

- 按去除首尾空白后的完整正则文本去重，区分大小写。相同正则换行号、换来源或再次出现，都不会重复建单或评论。未审核的规则仍会在每次运行日志中显示警告。
- 脚本会检查机器人创建的开放和已关闭 Issue。处理完可以直接关闭，删除 Issue 或清除正文中的隐藏标记会丢失对应的去重记录。
- 通知步骤使用内置 `GITHUB_TOKEN` 的 `issues: write` 权限。查询历史失败时暂停建单，通知失败不会阻止规则发布。下次运行会重新检查仍存在的未知正则。每轮最多一张 Issue，正文放不下的条目也留到后续检查。

#### 发布前验证

每次运行都要按顺序通过以下检查，即使上游内容没有变化也会执行。

1. [规则测试](tests/test_rules.py)检查源数据、正则处理、双端格式、映射和规则顺序。[通知测试](tests/test_notify_regex.py)模拟建单、跨来源去重和 API 异常。[日志测试](tests/test_mihomo_log.py)模拟一条命中记录分多次写入，确保脚本读到完整行再判断，策略错误或超时仍会失败。
2. [转换验证](tests/check_mihomo.py)在临时目录中将 INI 的订阅地址指向本次生成的本地清单，以模拟节点运行 Subconverter v0.9.0。逐条比对 YAML 中的规则、顺序、策略和参数，检查分组类型、倍率过滤以及 Claude AS399358 恰好出现一次。
3. Mihomo v1.19.36 先用 `-t` 校验完整 YAML，再在本机回环端口运行 [100 个业务用例](tests/mihomo_cases.csv)（78 个 TCP、22 个 UDP）和 [12 个局域网用例](tests/check_mihomo.py)。测试副本将内置 DIRECT 换为测试组，所有组只允许 REJECT。逐条核对协议、目标地址、端口和命中策略。此项验证路由选择，不验证真实节点、语音质量或 iPhone 客户端。

只有前面所有步骤成功，工作流才会提交并推送双端生成结果。任何步骤失败都会保留上次自动发布的版本。请在 `list/` 或生成脚本中修改规则，直接推送到 `main` 的文件在工作流运行前就已经公开。

在 Linux x86-64 上可用以下命令复现转换与内核测试。需要 Python 3.9+、venv 和 curl。[安装脚本](scripts/install-test-tools.sh)校验两个工具的固定 SHA-256，按上游校验文件验证 GeoIP 和 ASN 数据库，并在独立虚拟环境安装 PyYAML。升级工具时需同时更新版本和校验值。

```sh
tools="$(mktemp -d)/routing-tools"
bash scripts/install-test-tools.sh "$tools"
"$tools/venv/bin/python" -B tests/check_mihomo.py "$tools"
```

跳过的正则不计入可用规则数。本地补充和 IP 清单仍严格校验。上游下载失败、数据为空、格式异常、网段冲突、未识别的 ASN、过宽的公共域名或关键服务丢失时停止更新。脚本检查上游最低数量及输出数量相对前一版的变化，超出原数量的 65%–175% 范围会中止。先查 Actions 日志和上游变动，确认合理后再调整校验。测试通过后仅提交有变化的生成文件，两个平台共用一个提交。全局 INI 的策略组及其后的内容原样保留，前面的规则区和 Quantumult X 全局片段由生成器管理。生成目录的变更不会递归触发。不要在此公开仓库存放订阅链接、密钥或带节点凭据的 YAML。

在仓库根目录使用 Python 3.9+ 和 curl 执行以下命令。

```sh
python3 -B scripts/generate_rules.py
python3 -B -m unittest discover -s tests -v
python3 -B scripts/generate_rules.py --check
```

第一条联网生成，第二条离线测试，第三条联网比对且不写文件。用 `--source-dir 目录` 可离线读取所有上游缓存。按 URL 的文件名存放，GeoIP 文件加 `ip-` 前缀以区分同名域名清单，例如 `twitter.list` 和 `ip-twitter.list`。不要手改 `rules/` 下的生成结果。

域名数据来自 [MetaCubeX](https://github.com/MetaCubeX/meta-rules-dat) 和 [V2Fly 社区](https://github.com/v2fly/domain-list-community)。语音 IP 取自 [Sukka Ruleset](https://github.com/SukkaW/Surge)，经拆分、去重和双端格式转换，相关数据沿用 [AGPL-3.0](licenses/Sukka-AGPL-3.0.txt)。
