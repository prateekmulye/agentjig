# Work laptop setup (Windows 11, managed device)

Order matters: **file the IT requests first** ([it-requests.md](it-requests.md)),
because approvals are the long pole. Install while you wait.

Package IDs below are `winget` IDs. Confirm each one with `winget search <name>` before
installing. If your company has a software portal (Company Portal / Software Center),
install from there instead; it is the approved path.

## 1. Baseline tools

```powershell
winget install --id Git.Git -e
winget install --id Microsoft.VisualStudioCode -e
winget install --id Microsoft.PowerShell -e        # PowerShell 7
winget install --id Microsoft.WindowsTerminal -e
```

Git config for a corporate machine:

```powershell
git config --global user.name  "Your Name"
git config --global user.email "you@company.com"   # WORK email for work repos
git config --global core.autocrlf true
git config --global init.defaultBranch main
```

## 2. Language runtimes

```powershell
winget install --id astral-sh.uv -e               # Python toolchain; manages Python versions too
uv python install 3.12
winget install --id OpenJS.NodeJS.LTS -e
winget install --id Microsoft.OpenJDK.21 -e       # only if you build Java services
```

## 3. Containers (needs an IT decision)

Docker Desktop requires a **paid subscription** for use at large companies (the licensing
terms set employee and revenue thresholds; check Docker's current terms). Ask IT which
option is licensed:

| Option | Notes |
|---|---|
| Docker Desktop (licensed seat) | Smoothest. Uses the WSL2 backend |
| Podman Desktop | Apache-2.0. `podman compose` runs most compose files |
| Rancher Desktop | Apache-2.0. Choose the `dockerd (moby)` engine for docker CLI compatibility |

All three need **WSL2** (`wsl --install`), and that usually needs admin rights. Request it.

## 4. Codex

- Surfaces: CLI, IDE extension (VS Code), ChatGPT desktop app. Codex runs natively on Windows with a Windows sandbox; WSL is optional.
- Install the way your enterprise workspace documents it (VS Code extension marketplace, or the CLI per the Codex docs). Sign in with your **work** ChatGPT account.
- Sandbox: the docs list `elevated` (needs admin-approved setup), `unelevated` (weaker network isolation), and an MXC mode for recent Windows 11 builds. Use the strongest mode your machine supports.
- Then install this kit ([README](../../README.md)).

## 5. Corporate proxy / TLS inspection (the #1 time sink)

If `pip`, `uv`, `npm` or `git` fail with certificate errors, the company's TLS-inspecting
proxy is re-signing traffic. **Do not disable TLS verification.** Point tools at the OS
trust store instead:

```powershell
# uv: use the OS certificate store. Newer uv: UV_SYSTEM_CERTS / --system-certs;
# older uv: UV_NATIVE_TLS / --native-tls (deprecated). Check `uv help` for your version.
[Environment]::SetEnvironmentVariable("UV_SYSTEM_CERTS", "1", "User")
# pip: 24.2+ uses the system store by default; on older pip: pip config set global.use-feature truststore

# Node: export the corporate root CA (ask IT for the .cer/.pem) and point Node at it
[Environment]::SetEnvironmentVariable("NODE_EXTRA_CA_CERTS", "$HOME\certs\corp-root.pem", "User")

# Git: use Windows' certificate store
git config --global http.sslBackend schannel
```

If the company runs an internal package mirror (Artifactory/Nexus/Azure Artifacts), use
that. It is often the *only* approved source.

## 6. VS Code extensions (only if approved)

Python, Pylance, ESLint, Prettier, Docker/Container Tools, GitLens, the Power Platform
Tools extension (for `pac` CLI), and the Codex extension.

## 7. Power Platform CLI

```powershell
winget install --id Microsoft.PowerAppsCLI -e    # confirm the ID with winget search pac
pac auth create --environment <env-url>
```

With `pac` you can export and unpack Power Apps solutions into source control, so Codex can
read and diff them. **Do this for the existing Gemba app on day one.**

## 8. Folder layout

```
%USERPROFILE%\src\               <- all git repos (NOT inside OneDrive; sync + git = corruption)
<synced SharePoint library folders>  <- the data bridge (see the architecture doc). OneDrive places synced libraries
                                       under your profile; read the exact path in OneDrive settings
```

## Done when

- [ ] `git --version`, `uv --version`, `node --version`, `docker version` (or `podman version`) all succeed
- [ ] `codex` (or the IDE extension) answers a prompt using your work account
- [ ] `$enterprise-guardrails` appears in Codex's skill list
- [ ] `pac auth list` shows your environment
- [ ] The existing Gemba Power App is exported and unpacked into a git repo
