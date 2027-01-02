# Manta

[中文](README.md) · [Releases](https://github.com/AaronChou313/manta/releases)

Manta is a self-hosted web panel for Mihomo. One process serves the browser UI and manages a private core or attaches to an existing controller. No desktop app or Python runtime is required for release binaries.

## Install

Download the executable for your OS and CPU. Compare its SHA-256 with SHA256SUMS. Rename it to `manta` or `manta.exe`. On Unix, run `chmod +x manta`. The binaries are unsigned. Alternatively download and inspect the release installer, then run `sh setup.sh --install-core` or `.\setup.ps1 --install-core`. Without arguments these scripts only install the panel under ~/.local/bin or %LOCALAPPDATA%/Manta.

- First run: `./manta --install-core` downloads a pinned upstream core, checks its archive and launches the panel. Later, use `./manta`.
- Existing executable: `./manta --binary /absolute/path/to/mihomo`.
- Running core: `./manta --attach 9090 --secret-file /path/to/key`. Use a loopback controller and a file containing only its secret. No managed core starts in this mode.

Open http://127.0.0.1:9787. On Windows use `.\manta.exe` instead of `./manta`. Stop the foreground process before registering login startup with the same options and `--install-login`. Use `--remove-login` to unregister. The panel uses a per-user systemd unit, LaunchAgent or Windows Startup shortcut. Keep the binary at a stable path. Close any running copy before replacing it.

## Profiles and networking

Under 配置, import a trusted URL or YAML, select the profile, then start the core on 仪表盘. Edit the full source or add priority rules, one per line. Scheduled downloads replace the source and preserve priority rules. Enable updates every 1–43200 minutes or turn them off. Restore one of five previous revisions to recover source and rules and pause updates. The subscription URL stays unchanged. Managed listeners, credentials and TUN settings take precedence over YAML.

By default the UI and controller listen on loopback. Use SSH forwarding for remote access. Anyone with panel access can read managed profiles and change networking. Protect the state directory (~/.config/mihomo-web/portable or --state) and backups. Do not run the web service as root.

Opt in to user proxy controls with --desktop-proxy (macOS, Windows Internet Settings or GNOME). --manage-tun exposes a switch only for an already capable managed core. It grants no privileges and installs no drivers. Keep a separate recovery channel before changing routes. Other clients may conflict. Use --attach for an existing system service.

Optional login & LAN access are disabled by default. Configure scrypt-hashed credentials with `manta --set-auth [USERNAME]` (saved in `<state>/auth.json`, mode 0600), then enable `--auth` (loopback with login) or `--lan-web` (private-LAN listener on 0.0.0.0, enforcing login, private-IP allowlist, and rate limiting). Pass `--lan-proxy 192.168.50.0/24` to expose the LAN proxy toggle restricted via Mihomo `lan-allowed-ips`. All flags persist with `--install-login`.

Attached mode leaves profile ownership with the original service. MANTA_CONFIG opts into editing rules on one absolute file, MANTA_BINARY sets the validator, MANTA_REFRESH points to a trusted Python refresh hook, MANTA_PYTHON selects its interpreter in packaged mode. MANTA_PRIORITY=1 requires a hook that copies x-manta-priority from the previous local file and prepends it exactly once to incoming rules. Never trust that field from an upstream feed.

## Build

Use a clean Python 3.12 virtual environment. Run `python -m pip install . pyinstaller==6.22.3`, `python -m unittest discover -v`, `python .github/build.py` and `python .github/smoke.py` with Mihomo on PATH. Each OS builds its own binary.

## Multiple profiles

Use + to import a URL, QR image, local YAML or custom text. QR decoding runs locally using jsQR 1.4.0 (Apache-2.0). Select a card to switch. Right-click or use the overflow menu to edit, compare rules, copy to a local profile or export. Protect exported credentials.

For attached cores, MANTA_LIBRARY=1 explicitly enables profile switching with MANTA_CONFIG and MANTA_BINARY. The original .system snapshot retains host networking. Only outbound definitions and rules change. MANTA_KEEP_DIRECT=1 retains leading direct rules. An optional MANTA_AFTER_LOAD JSON argument array runs after reload and rollback. Coordinate any external writer with config.lock and skip updates while x-manta-selection is present. Switch back to the system card before disabling library management.

## 0.4 profile workspace

Edit nodes, dialer-proxy chains, groups and rules visually. Writing back reformats YAML and removes comments. Save reusable rule templates or prepend library-wide rules before profile overrides. Manual single-profile updates preview a five-minute snapshot. Scheduled and batch refreshes remain automatic. Camera capture needs a secure browser context.

Encrypted feeds accept native age X25519 identities. Decrypted profiles and identities stay in the private state directory. Passphrase-encrypted library backups include profile history, templates and rules, excluding host configuration and login settings. HTTPS WebDAV push and merge are manual. Restored entries have scheduling paused. Use HTTPS or SSH forwarding for credentials.
