# Manta

[English](README.en.md) · [下载发行包](https://github.com/AaronChou313/manta/releases)

[![Cross-platform tests](https://github.com/AaronChou313/manta/actions/workflows/test.yml/badge.svg)](https://github.com/AaronChou313/manta/actions/workflows/test.yml) · [Apache-2.0](LICENSE)

Run a local Mihomo instance or connect to an existing controller from a browser. Python 3.11+ on macOS, Windows and Linux. No Electron or frontend build required. Use an existing [Mihomo](https://github.com/MetaCubeX/mihomo) binary or install one with `manta --install-core`.

原仓库 `mihomo-web` 已更名为 `manta`。已有检出可执行 `git remote set-url origin https://github.com/AaronChou313/manta.git`。原安装目录、服务名、状态目录和 `mihomo-web` 命令继续可用。

## 单文件部署

从发行页下载对应系统与架构的可执行文件，用 SHA256SUMS 核对摘要。二进制未签名。Windows 重命名为 manta.exe 后执行 `.\manta.exe --install-core`。Linux 或 macOS 重命名为 manta 后执行 `chmod +x manta` 和 `./manta --install-core`。以后直接启动，无需重复安装内核。

也可以下载并检查发行页的安装脚本，执行 `sh setup.sh --install-core` 或 `.\setup.ps1 --install-core`。不传参数仅安装面板到 ~/.local/bin 或 %LOCALAPPDATA%/Manta。升级前先停止旧实例，保留状态目录。

## 配置与更新

独立托管模式支持编辑完整 YAML 原文、按分钟更新（1–43200，可关闭），保留最近五次变更。优先规则每行一条，下载后置于上游规则之前。恢复历史会还原原文和优先规则，保留当前订阅地址并暂停自动更新。监听端口、密钥及网络开关由管理器控制。

`--desktop-proxy` 开放 Windows 用户代理、macOS 当前网络服务或 GNOME 代理开关。`--manage-tun` 仅为已有相应权限的内核开放 TUN 开关，初始关闭，不自动提权或安装驱动。不要以管理员身份运行面板。切换网络前保留独立救援通道。

### 可选登录与局域网模式

默认关闭登录且仅监听 `127.0.0.1:9787`。如需在实验室/机房等可信局域网开放面板或共享代理：

```sh
manta --set-auth admin                                           # 交互或 stdin 写入 scrypt 哈希凭据（auth.json，0600）
manta --lan-web --desktop-proxy --lan-proxy 192.168.50.0/24      # 局域网监听 0.0.0.0（强制登录，仅放行私网段）+ 按网段共享 7890
```

- `--auth` 仅启用登录保护（仍限回环）；`--lan-web` 自动强制要求已配置凭据，拒绝无密码局域网暴露，并内置私网段过滤与 5 次失败限流。
- `--lan-proxy CIDR[,CIDR...]` 在仪表盘开放「局域网共享」开关，Mihomo 侧严格按 `lan-allowed-ips` 放行指定私网段。上述参数均支持配合 `--install-login` 持久化到自启服务。

## 从源码安装

在已安装 Python 和 Git 的终端执行。建议使用独立环境，或用 pipx install 替代下面的 pip install。

```sh
python -m pip install git+https://github.com/AaronChou313/manta.git
```

首次启动时任选一种方式。

| 场景 | 命令 |
|---|---|
| 同时安装内核并启动 Web 服务 | `manta --install-core` |
| 复用已安装的内核 | `manta` |
| 指定内核 | `manta --binary "/path/to/mihomo"` |
| 下载内核并注册登录自启 | `manta --install-core --install-login` |

`--install-core` 从 [Mihomo v1.19.36](https://github.com/MetaCubeX/mihomo/releases/tag/v1.19.36) 下载 Windows、macOS 或 Linux 的 x64 / ARM64 包，校验 SHA-256 后写入当前状态目录的 `bin` 子目录。重复指定会重新下载并替换这份私有内核，不修改系统内核。后续直接运行 `manta`，优先使用私有内核，再查找 PATH。自定义 `--state` 时请保持相同路径。已有运行中的内核请用 `--attach`，避免端口冲突。

打开 <http://127.0.0.1:9787>。仅安装了内核时，确保 mihomo 或 mihomo.exe 在 PATH 中，或运行 `mihomo-web --binary "内核完整路径"`。在「配置」添加可信订阅或 YAML，选择配置后在仪表盘启动。应用程序可使用 127.0.0.1:7890 作为 HTTP 或 SOCKS 代理。不要与已有客户端争用端口。

| 场景 | 启动方式 | 权限和数据 |
|---|---|---|
| 独立托管 | `mihomo-web` | 普通用户运行，管理独立进程、订阅、刷新、校验和配置切换。关闭 Web 服务时停止子进程，保留上次启用状态 |
| 已有内核 | `mihomo-web --attach 9090 --secret-file "密钥文件路径"` | 使用已有 external-controller 的回环端口。文件仅放密钥原文。无密钥时省略该参数。读取代理提供方、连接和规则，允许测速、切换策略和断开连接。保留原服务的配置和生命周期管理权 |
| Mac 系统 TUN | 见下方独立安装步骤 | 专用特权守护程序，不与上面两种方式同时占用同一端口 |

通用模式默认只监听回环，不修改系统代理、TUN 或防火墙。已有内核无法通过标准控制接口还原原始订阅链接，外部模式仅展示内核报告的提供方。控制器应绑定 127.0.0.1 并设置密钥。远程访问推荐使用 SSH 本地端口转发。请勿将控制台直接公开。

默认配置目录为 `~/.config/mihomo-web/portable`。用 `--state` 指定独立目录，`--port` 修改网页端口，托管模式可用 `--mixed-port`、`--controller-port` 修改默认 7890、19090。每个实例使用单独目录和端口。不要分享状态目录。运行 `mihomo-web --help` 查看参数。

## 登录后后台运行

确认前台运行正常后，先用 Ctrl+C 退出，再将同一组启动参数附在 `mihomo-web --install-login` 后。使用 `mihomo-web --remove-login` 取消。保留 Python 环境、内核和密钥文件的安装路径。不要使用管理员账号运行通用模式。

- macOS 使用用户 LaunchAgent，Linux 使用 systemd 用户服务，注册后立即启动。Linux 可用 `journalctl --user -u manta-portable` 查看日志。
- Windows 在当前用户启动文件夹创建快捷方式，源码安装使用 pythonw.exe，打包版直接启动可执行文件，下次登录生效。删除快捷方式不会终止当前进程。
- 这些是登录启动项，未登录的服务器需自行配置用户服务的持久化。Mac 系统 TUN 安装请使用下节的专用方案。

## macOS 专用系统服务

面向需要远程管理的 Mac。系统服务负责代理内核与 TUN，用户登录后启动 Web 服务，关闭浏览器不影响代理。界面参考 FlClash。仅面向可信单用户环境，没有用户账号、角色隔离或公网访问防护。

### 从源码安装

准备 macOS、Command Line Tools（含 /usr/bin/python3）、[uv](https://docs.astral.sh/uv/) 和可信的 Mihomo 可执行文件。先检查源码和二进制来源，避免同时运行其他代理或 VPN。首次启用 TUN 前确保有本地恢复手段。

```sh
command -v mihomo
sudo /usr/bin/python3 -I install-daemon.py --binary "$(command -v mihomo)"
bash install.sh
```

打开 <http://127.0.0.1:9787>，在配置页导入可信的 Clash/Mihomo YAML 或订阅，选择配置后在仪表盘启动内核。全新安装默认停机。此模式混合代理端口 7891，控制接口仅监听回环 19090。系统代理、TUN 和局域网共享分别控制。

- 系统服务默认名为 `local.mihomo-web.daemon`，将程序和内核复制到 `/Library/Application Support/MihomoWeb`。升级时重新执行安装命令，可省略 `--binary` 保留内核。每次都要带上原有定制参数。用 `--exclude` 指定额外绕过 TUN 的 CIDR，用 `--lan` 明确允许共享的网段，多个值用逗号分隔。远程管理地址应先加入绕过列表。
- 用户服务默认名为 `local.mihomo-web`，直接使用检出目录及其 .venv。更新 Python 或依赖后重新运行 `bash install.sh`。配置库默认在 `~/.config/mihomo-web`，可通过 `MIHOMO_WEB_STATE` 更改。订阅、导出文件、日志和系统服务目录可能含有敏感数据，请勿分享。
- Web 默认只监听回环。如需可信反向代理，在执行 install.sh 时设置 `MIHOMO_WEB_HOSTS`（保留 127.0.0.1，逗号分隔）、`MIHOMO_WEB_GATEWAY`（实际连接来源 IP）和 `MIHOMO_WEB_HOST`（精确 Host）。`MIHOMO_WEB_PORT` 设置端口，`MIHOMO_WEB_LAN_HOST` 设置展示地址，`MIHOMO_WEB_PRIVATE_DOMAINS` 指定订阅直连域名后缀。请在上游限制访问。能够访问的人可导出凭据、操作网络及关闭连接。
- 测速会请求 Google 204，外网信息和连通性探测涉及 ipinfo.io、Google、GitHub、OpenAI 和 Gemini。延迟不表示吞吐量或账号可用性。

## 代码导读

| 关注点 | 实现 |
|---|---|
| 特权边界 | [daemon.py](daemon.py) 负责校验配置、启动及停止上游进程、管理 TUN 和控制接口。[broker.py](broker.py) 经权限 0600 的 Unix socket 访问限定接口 |
| 部署 | [install-daemon.py](install-daemon.py) 管理系统 LaunchDaemon，[install.sh](install.sh) 管理用户 LaunchAgent |
| Web API | [server.py](server.py) 校验来源和写请求头，并处理策略、测速、连接与日志 |
| 配置管理 | [profiles.py](profiles.py) 维护本地配置库、下载与刷新订阅。[system_proxy.py](system_proxy.py) 保存和恢复系统代理 |
| 可观测性 | [telemetry.py](telemetry.py) 采集流量、出口与连通性。[static](static/) 实现仪表盘、请求和配置等页面 |
| 节点交互 | [view-proxies.js](static/view-proxies.js) 支持单节点、本组、全部测速，按实际节点去重，逐卡显示等待动画和结果 |

比较其他项目时可分别检查内核生命周期、特权边界、断开桌面后的行为、订阅更新失败处理、接口权限和测速交互。协议、转发和规则匹配由上游 Mihomo 实现。此仓库不含上游二进制、订阅或部署实例。

## 测试

```sh
uv venv --python '>=3.11' .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m unittest -v test_mihomo test_portable
```

测试使用临时状态和模拟接口。PATH 中有 mihomo 时也会启动独立的非 TUN 内核。测试不覆盖真实系统路由变更、重启恢复或浏览器端渲染。


## 许可

本项目使用 [Apache License 2.0](LICENSE)。上游 Mihomo 由用户另行安装，遵循其自身许可证。测试流程只在临时目录下载并验证上游内核，发布包不包含该二进制。

## Manta 接管已有服务

安装后可使用 `manta` 或原命令 `mihomo-web`。原状态目录、登录服务和 Python 包名保持兼容。
默认 `--attach` 仅查看提供方、操作运行中的代理。要在「配置」管理单个外部配置，可在启动进程前设置绝对路径环境变量。

| 环境变量 | 用途 |
| --- | --- |
| MANTA_CONFIG | 与当前内核对应的 config.yaml。启用规则 YAML 编辑、校验、热加载和上一版恢复 |
| MANTA_BINARY | 校验用内核，默认在 PATH 查找 mihomo |
| MANTA_REFRESH | 可选的可信 Python 刷新脚本，由当前解释器启动，无参数，工作目录为配置目录。脚本负责下载、校验、加载和原子替换，失败应保持原配置并返回非零 |

仅在可信管理环境启用。浏览器可以读取和修改分流规则。配置旁的 url 文件仅提取主机名展示。
备份 config.previous 含完整凭据，请限制目录权限。恢复会交换当前配置与上一版。更新订阅可能覆盖手动规则。
Unix 编辑时独占 config.lock，定时任务与刷新脚本应使用同一个 flock。Windows 请避免其他写入器并发修改配置。

打包版刷新钩子需要 Python，可用 MANTA_PYTHON 指定。MANTA_PRIORITY=1 仅用于支持优先规则的钩子。刷新时忽略远端 x-manta-priority，从本地旧配置读取该字段并前置到新规则一次。

## 多配置与外部配置库

在「配置」用 ＋ 添加订阅链接、二维码图片、YAML 文件或自定义配置。二维码图片由随包的 [jsQR 1.4.0](https://github.com/cozmo/jsQR)（Apache-2.0）在浏览器本地解码，仅识别 HTTP(S) 订阅。点击卡片切换，右键或点击 ••• 编辑、扩展规则、复制、导出及对比。远程订阅按分钟设置自动更新，手动副本不关联原链接。配置原文和导出文件可能包含凭据。

外部接管默认保持只读。在已指定 MANTA_CONFIG 和 MANTA_BINARY 的可信管理环境，可设置 MANTA_LIBRARY=1 开启多配置。MANTA_SYSTEM_NAME 设置系统卡片名称，MANTA_KEEP_DIRECT=1 保留系统前导直连规则。MANTA_AFTER_LOAD 可选，值为固定的 JSON 命令参数数组，成功加载和回滚后执行，不经过 shell。只导入可信来源。外部模式仅替换代理、代理组、提供方和规则，系统网络参数保留。首次切出保存同目录的 .system 快照，切回时恢复。若原服务有定时写入器，必须在同一把 config.lock 下检查 x-manta-selection，非空时跳过写入。禁用前先切回系统配置。不要把管理接口暴露在公网。

## 0.4 配置工作台

- 「配置 → 可视化编辑」管理节点、前置代理（dialer-proxy）、代理组和规则。写回 YAML 会重新排版、移除注释，保存前可检查原文。远程配置的原文会被之后的订阅同步替换，持久规则请用优先规则。
- 匹配顺序为保留的系统直连规则、配置库全局规则、单份配置优先规则、上游规则。模板按追加时复制，不联动修改。系统卡片不参与全局覆写。
- 单个订阅同步可预览原文差异，五分钟内确认应用；定时更新、全部同步仍直接刷新。预览可能含凭据。age 支持原生 X25519 身份字符串及二进制或 ASCII 装甲订阅，本机配置库包含解密后的配置和私钥，请保护状态目录。
- 「备份与 WebDAV」用 age 口令加密配置库、历史、规则与模板，不包含宿主系统配置、登录账号或运行状态。WebDAV 使用 HTTPS 文件 URL 手动上传或合并，不保存服务器密码。恢复不会切换配置，新增项不自动刷新。口令丢失无法恢复。
- 相机扫码需要浏览器允许摄像头及 HTTPS 或 localhost。不具备条件时可导入二维码图片。请通过可信 HTTPS 或 SSH 隧道管理，避免在明文 LAN 传递密码。
