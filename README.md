# OpenClash 与 Quantumult X 分流配置

[OpenClash 全局配置](clash-all-global.ini) · [Quantumult X AI 片段](quantumultx-ai.conf) · [Quantumult X YouTube 片段](quantumultx-youtube.conf) · [更新记录](https://github.com/Sheltonieh/clash/actions/workflows/update-rules.yml) · [原 OpenClash 配置视频](https://www.youtube.com/watch?v=S2l_0g4EOHk&t=2s)

## 选择出口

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
| [YouTube-IP](rules/clash/YouTube-IP.list) · [QX](rules/quantumultx/YouTube-IP.list) | 🎬 流媒体 | [blackmatrix7 YouTube](https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/refs/heads/master/rule/Clash/YouTube/YouTube.list) 的 IPv4、IPv6 网段 |
| [YouTube](rules/clash/YouTube.list) · [QX](rules/quantumultx/YouTube.list) | 🎬 流媒体 | 同一上游中未被优先清单覆盖的域名和关键词 |

## OpenClash

1. 在支持 Subconverter 的订阅转换配置中使用[全局 INI 的原始地址](https://raw.githubusercontent.com/Sheltonieh/clash/refs/heads/main/clash-all-global.ini)，重新生成订阅并加载到 Mihomo 内核。旧的 [clash-all.ini](clash-all.ini) 与旧清单仍可独立使用。
2. 在面板确认 `🟠 Claude` 仅列出具体节点。若过滤后没有可用节点，请检查订阅名称及转换器的空组处理，避免回落到直连。原有 8 个自动组继续排除倍率节点。
3. 更新上游后需要重新转换订阅才能获得新规则。建议客户端也每日更新。检查最终 YAML 中 AI 规则位于 GitHub、Twitter、Microsoft、Google 等通用规则之前，IPv6 与 ASN 均存在。

[Subconverter v0.9.0](https://github.com/tindy2013/subconverter/blob/v0.9.0/src/generator/config/ruleconvert.cpp) 会跳过外部清单里的 `IP-ASN`。INI 额外内联了 `[]IP-ASN,399358,no-resolve`，用该版本转换后只保留一条。支持外部 ASN 的其他转换器可能保留两条同策略规则。ASN 判断依赖内核的 ASN 数据库。[Mihomo 的 no-resolve](https://wiki.metacubex.one/config/rules/#no-resolve) 避免专为 IP 规则触发 DNS 解析，目的 IP 已知时仍可命中。

### YouTube 分流

全局 INI 先匹配 [YouTube 专用域名](list/YouTube-Priority.list)，包括网页、音乐、嵌入播放器、视频 CDN、头像、API 和 `youtube-ui.l.google.com` 等主机。AI 规则之后、Google 规则之前，另将两个 IPv4 和一个 IPv6 的 YouTube 网段交给 `🎬 流媒体`。这些 IP 规则使用 `no-resolve`。

剩余域名和关键词放在 Google 之后，保留 Google 下载和地图对 `gvt1.com`、`gvt2.com` 部分子域的优先权。其他 `l.google.com` 主机仍走 Test。共享的 Google 登录主机、通用 API 和缺少域名的共享 IP 无法仅靠规则区分请求来自哪个应用。

两端由同一次构建生成三份清单。旧的 `list/YouTube.list` 仅供旧版 INI 使用，里面的 `199.16.158.0/24` 属于 [Twitter 地址段](https://ipregistry.co/AS13414/199.16.156.0/22)，不再作为全局配置的 YouTube 网段。

## iPhone · Quantumult X

### 只新增 YouTube

备份手机配置，打开 [YouTube 合并片段原文](https://raw.githubusercontent.com/Sheltonieh/clash/refs/heads/main/quantumultx-youtube.conf)。已有 `🎬 流媒体` 策略时跳过 `[policy]`，否则将片段中的 `static` 行加入现有 `[policy]`，手动选好流媒体出口。保留原有 AI、节点、重写、脚本和 MITM 设置。

将三条 URL **分别放到** `[filter_remote]` 的对应位置。每条均使用原生格式、绑定 `🎬 流媒体`，每天更新一次。

| 资源 | 放置位置 | 用途 |
| --- | --- | --- |
| `YouTube-Priority` | Test、Google 和其他宽泛资源之前 | 视频播放、封面、头像、API 和嵌入播放器 |
| `YouTube-IP` | AI 和 OpenAI-Voice 之后、Google 之前 | 直接连接 YouTube 网段的流量 |
| `YouTube` | Google、Test 之后，通用代理和兜底之前 | 地区站点、共享 CDN 后缀和关键词 |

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

YouTube 补充域名写入 [YouTube-Priority.list](list/YouTube-Priority.list)，仅使用专用的完整域名或后缀。生成器会拆出上游 IP，去掉已由优先清单覆盖的重复项，并检查 AI 交叉匹配。不要把 `gvt1.com` 等共享后缀或关键词放入优先清单。

AI 补充规则编辑 [Claude-Extra.list](list/Claude-Extra.list) 和 [AI-Extra.list](list/AI-Extra.list)。后者按 `[OpenAI]`、`[Gemini]`、`[AI-Other]` 分类。精确主机写 `DOMAIN,api.example.org`，包含根域及子域写 `DOMAIN-SUFFIX,example.org`，谨慎使用 `DOMAIN-KEYWORD`。MetaCubeX 的普通行按精确主机解析，`+.` 表示根域和所有子域。

希望某个上游服务改由后续规则接管时，在 `[Exclude]` 下添加完整覆盖它的规则。例如 `DOMAIN-SUFFIX,huggingface.co`。其他下载后缀需分别列出。排除项只作用于上游域名，本地补充仍生效。若只想从宽后缀中排除单个子域，需先排除宽后缀再补回所需的具体主机。关键服务受测试保护，调整其归属需同步更新测试。

Claude 的 IP 段在本地按官方 **Inbound** 部分维护，不抓取易变的网页，也不加入 Anthropic 访问外部系统的 Outbound 地址。若官方变更，更新本地 CIDR 和对应测试。ASN 变化还需复核 INI 内联规则及脚本白名单。

### 每日同步和故障处理

[GitHub Actions](.github/workflows/update-rules.yml) 每天计划在台北时间 04:17 执行，实际开始时间可能有延迟。修改补充文件、生成器、测试、配置或工作流并推送至 `main` 也会触发。在 Actions → Update AI and YouTube rules → Run workflow 选择 `main` 可手动重试。

上游下载失败、数据为空、格式异常、网段冲突、未识别的 ASN、过宽的公共域名或关键服务丢失时停止更新。脚本检查上游最低数量及输出数量相对前一版的变化，超出原数量的 65%–175% 范围会中止。先查 Actions 日志和上游变动，确认合理后再调整校验。测试通过后仅提交有变化的生成文件，两个平台共用一个提交。生成目录的变更不会递归触发。不要在此公开仓库存放订阅链接、密钥或带节点凭据的 YAML。

在仓库根目录使用 Python 3.9+ 和 curl 执行以下命令。

```sh
python3 -B scripts/generate_rules.py
python3 -B -m unittest discover -s tests -v
python3 -B scripts/generate_rules.py --check
```

第一条联网生成，第二条离线测试，第三条联网比对且不写文件。用 `--source-dir 目录` 可离线读取缓存的 `anthropic.list`、`openai.list`、`google-deepmind.list`、`category-ai-!cn.list`、`ai.txt` 和上游 `YouTube.list`。不要手改 `rules/` 下的生成结果。

域名数据来自 [MetaCubeX](https://github.com/MetaCubeX/meta-rules-dat) 和 [V2Fly 社区](https://github.com/v2fly/domain-list-community)。语音 IP 取自 [Sukka Ruleset](https://github.com/SukkaW/Surge)，经拆分、去重和双端格式转换，相关数据沿用 [AGPL-3.0](licenses/Sukka-AGPL-3.0.txt)。
