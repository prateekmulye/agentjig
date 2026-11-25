# IT / Quality request pack

File these on **day one**, all at once. Each item lists the ask, why it's needed, and the
fallback if the answer is no, so a "no" never blocks delivery.

| # | Ask | Why | Fallback if "no" |
|---|---|---|---|
| 1 | OK to mirror this Codex kit into the company GitHub org (I'm the org admin) and install it from there, including the opt-in agentjig guard hook? (Show them [SECURITY.md](../../SECURITY.md).) | Codex can restrict marketplaces with `restrict_to_allowed_sources`; hooks need review | Copy skills into each project's `.agents/skills/` by hand |
| 1b | Are GitHub Actions (GitHub-hosted runners) allowed for the org's private repos, and which code-security features (secret scanning, push protection, code scanning, dependency review) does the license include? | CI and supply-chain gates | Run the same checks locally before each PR; keep CI to lint + tests |
| 2 | WSL2 + a licensed container runtime (Docker Desktop seat, or Podman/Rancher approved) | Local Postgres, local AI worker | Run the Python worker natively; use SQLite for prototypes |
| 3 | Package source: allowed to use PyPI/npm directly, or via an internal mirror? Corporate root CA file | Proxy/TLS errors | Mirror only; vendor wheels through the approved path |
| 4 | Model weights: approval to download specific open-weight models (list them with licenses) from Hugging Face or an internal mirror | Gemba vision/audio analysis | Non-AI MVP first. Rule-based tagging plus human categories still ship |
| 5 | GPU: does the laptop have a discrete GPU? If not, is there a shared workstation or VM with one? | Vision model speed | CPU-sized models, batch overnight |
| 6 | Power Apps licensing: do Gemba users have **Power Apps Premium**? (It's needed for premium connectors and Dataverse; code apps' licensing is to verify.) | Decides the capture-app architecture | Standard connectors only: SharePoint + OneDrive bridge (see docs/architecture/m365-local-compute.md) |
| 7 | Entra ID app registration with `Sites.Selected` on **one** SharePoint site (admin consent) | Lets a local service read and write SharePoint directly via Graph | OneDrive-sync bridge + Power Automate (no registration needed) |
| 8 | A dedicated SharePoint site per app, with owners, retention label, and sensitivity label | Data governance, backup target | Use an existing team site with a dedicated library |
| 9 | **Quality:** are Gemba records or schedules GxP records? (Do they feed CAPA, deviations, batch records, or release decisions?) | Sets the validation burden (Part 11, CSV/CSA) | Assume GxP until Quality says otherwise |
| 10 | **HR/Privacy:** photos and audio may capture employees. What are the policy, notice, and retention rules? Are face blurring and voice notes allowed? | Privacy, works councils (EU sites) | Capture equipment/area only; blur faces at capture |
| 11 | SAP: read access to the export the scheduler already uses (same transaction or report), as a file. No live integration | Scheduling engine input | Scheduler drops the export into a synced folder exactly as today |
| 12 | Always-on host for the local worker (a plant PC/VM on the network) | A laptop sleeps; jobs stall | Run on the laptop during the pilot; document it as a known limit |
| 13 | **HR / HRIS owner:** a scheduled report export from Workday or the time-and-attendance system (skills/certifications, shift pattern, availability, plant calendar) with pseudonymous IDs, delivered to a restricted SharePoint library. No pay, performance or absence reasons. Plus HR's labor rules (max hours, rest time, overtime) in writing | Staff-aware scheduling | Manual workforce workbook maintained by the supervisor |

## Email template

> Subject: Approval request – local tooling for <Gemba / Scheduling> pilot
>
> I'm building pilot versions of <apps> that run entirely on company systems
> (M365 + my laptop), with no external cloud services. Before I proceed, I need decisions on
> the attached items. Each has a fallback, so a "no" is a fine answer; I just need to
> know which path to take. The AI tooling kit I use contains only instructions (no code
> that runs automatically, no data); its security statement is attached.
