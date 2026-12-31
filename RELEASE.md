Manta 0.3.0 · Web-only Mihomo manager / 自托管 Mihomo Web 面板

Download the binary matching your OS and CPU, verify SHA256SUMS and mark it executable on Unix. Run with --install-core to download a pinned Mihomo, or --attach PORT to connect to an existing controller. Open http://127.0.0.1:9787. No Python required.

下载对应系统和架构的文件，核对 SHA256SUMS。Linux 和 macOS 需添加执行权限。首次启动可加 --install-core 下载内核。已有内核可用 --attach PORT。系统代理与 TUN 默认关闭。安装脚本不带参数时只安装面板。

Includes a YAML editor, five revisions, persistent priority rules and scheduled updates in managed mode. External mode preserves the original service's ownership. Unsigned binaries, no bundled core. Windows x64, Linux x64/ARM64, macOS Intel/Apple Silicon.
