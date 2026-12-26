<div align="center">

**English** · [Türkçe](README.tr.md)

<img src="docs/images/mark.png" alt="" width="68">

# GCodeUltra

**A desktop and terminal coding assistant for Windows**

Open a project on your desktop, take over a running task from the terminal, and manage your model and GPU in one place.

[![Windows checks](https://github.com/TXZI99/GCodeUltra/actions/workflows/windows.yml/badge.svg?branch=main)](https://github.com/TXZI99/GCodeUltra/actions/workflows/windows.yml)
[![Release](https://img.shields.io/badge/v1.1.0-prerelease-45d6bf?style=flat-square)](https://github.com/TXZI99/GCodeUltra/releases/tag/v1.1.0)
[![License](https://img.shields.io/badge/License-CC_BY--NC--SA_4.0-475569?style=flat-square)](LICENSE)

**[Download for Windows x64](https://github.com/TXZI99/GCodeUltra/releases/download/v1.1.0/GCodeUltra-Setup.exe)** · [Installation](#install) · [Google Cloud](#cloud) · [Commands](#commands) · [Troubleshooting](#help)

![GCodeUltra scans the Orbit sample project and counts two Python files and one Markdown file](docs/images/en-scan.gif)

<sub>Orbit sample project · Local scan · No model or cloud account required</sub>

</div>

## Where should I start?

| Goal | First step | Requirements |
| --- | --- | --- |
| See what’s in a folder | Select **Scan project** | Windows x64 |
| Review or edit code | Outline the task with `/plan` | A connected model |
| Continue a desktop task in the terminal | Open `gcu` in the same folder and enter `/takeover` | A running task |
| Run a model on Google Cloud | Open **GPU management → Price and time** | A project with billing enabled, sufficient quota and available capacity |

> [!WARNING]
> GCodeUltra is a free community project. **Google Cloud resources can incur charges even with credit protection enabled.** GPU provisioning, cleanup after a disconnect and persistent storage still need end-to-end testing on live infrastructure.

<a id="install"></a>
<a id="kurulum"></a>
## Installation

**Language in 1.1.0** · English is the default. Choose **Settings · Language** in the sidebar or run `gcu language tr` for Turkish and `gcu language en` for English. Inside a session, use `/language tr` or `/language en`. The preference applies to the desktop and terminal across projects. Existing messages and third-party tool output stay in their original language.

### 1. Download the Windows installer

Save [GCodeUltra-Setup.exe](https://github.com/TXZI99/GCodeUltra/releases/download/v1.1.0/GCodeUltra-Setup.exe) and [SHA256SUMS.txt](https://github.com/TXZI99/GCodeUltra/releases/download/v1.1.0/SHA256SUMS.txt) in the same folder. The installer includes the Python runtime. Git Bash is optional.

### 2. Verify the download

The installer is **unsigned**. Open PowerShell in the download folder and compare the installer’s SHA-256 hash with the published checksum.

```powershell
$hash = (Get-FileHash .\GCodeUltra-Setup.exe -Algorithm SHA256).Hash
$listed = Get-Content .\SHA256SUMS.txt | Where-Object { $_ -match '  GCodeUltra-Setup\.exe$' }
if ($listed -ne "$hash  GCodeUltra-Setup.exe") { throw "Checksum mismatch. Do not install." }
"SHA-256 verified."
```

### 3. Install and open your first project

1. Once you see `SHA-256 verified.`, run `GCodeUltra-Setup.exe` and follow the setup wizard.
2. Open **GCodeUltra** from the Windows Start menu.
3. Select **Choose project** in the upper left. Start with a small folder you trust.
4. Select **Scan project**. You should see a file count, total size and a breakdown by extension. This scan runs locally without starting a GPU.

<details>
<summary>View the desktop workspace</summary>

![Project chat with the local scan shortcut and permission selector](docs/images/en-workspace.png)

</details>

### 4. Try the terminal

Open a **new PowerShell or Git Bash window** in the same project folder.

```powershell
gcu --version
gcu scan
gcu
```

The first command should print `GCodeUltra 1.1.0`. The second runs a local scan. The third opens an interactive session. Enter `/help` to list the available commands.

<a id="cloud"></a>
<a id="bulut"></a>
## Connect to Google Cloud

Skip this section for local scans. If you already have a model tunnel, run `gcu status` to check the connection first.

### 1. Connect your account and project

You’ll need Google Chrome and the Windows OpenSSH client. Open **Google Cloud → Sign in with Google**. If the Google Cloud CLI is missing, GCodeUltra asks before installing it.

1. Select **List projects**. Check the project ID and default zone.
2. Select **Connect project**, then **Verify status**. Review each request to create a project, link billing or enable APIs.
3. To check your promotional credit, select **Connect credit page**. Sign in with the correct account in the separate Chrome profile, then select **Refresh**. GCodeUltra reads only the *Welcome credit* entry. Check whether your chosen services qualify for that credit.

![Google Cloud project connection and Welcome Credit verification](docs/images/en-cloud.png)

### 2. Choose a GPU and model

In **Model library**, choose the GPU first, then the model. For your first session, leave the context length on **Automatic** and storage on **Temporary disk**. Changes apply to the next session.

![Switching between G4, L4 and A100 profiles changes the model, context length and estimated VRAM](docs/images/en-profiles.gif)

If the memory estimate exceeds the GPU’s capacity, try a smaller model or a shorter context. Use `/matrix` to check runtime support and `/vram g96 q2-q4_k_m` for a sample memory estimate. The installer does not include model weights.

<details>
<summary>View the model library and Hugging Face controls</summary>

![Hugging Face repository field and built-in Qwen profiles](docs/images/en-models.png)

</details>

### 3. Preview the cost

In **GPU management**, choose a location, duration, currency and credit reserve. Select **Price and time** to preview the estimate without starting a VM. Automatic pricing includes a 20% buffer. Network traffic, taxes and persistent storage can add to your bill.

![GPU controls for Spot pricing, credit reserve, SSH and resource deletion](docs/images/en-gpu.png)

### 4. Start a session and connect

If you accept the estimated cost and processing location, select **Protected start**. Follow setup under **Status**. Once the model is ready, select **Connect SSH** and return to project chat. Try a read-only task first.

```text
/plan How do I run this project’s tests? Identify gaps in coverage and list the relevant files.
```

### 5. Check your resources when you finish

**Stop search** stops new attempts. An outstanding request may still succeed. Check **Status**. To remove a provisioned VM and its temporary disk, select **Delete VM and disk** or run these commands in a terminal.

```powershell
gcu cloud session
gcu cloud stop
```

Check the VM name before typing `SIL` to confirm deletion. Verify the result in Google Cloud’s [VM list](https://console.cloud.google.com/compute/instances) and [disk list](https://console.cloud.google.com/compute/disks). Closing the window alone leaves resources running. Manage persistent disks and Cloud Storage objects separately.

[Spot search, credit limits and storage guide (Turkish) →](docs/operations.md)

<a id="commands"></a>
<a id="komutlar"></a>
## Everyday commands

Run `gcu` in your project folder, then enter these commands at the chat prompt.

| Command | What it does |
| --- | --- |
| `/language en` · `/language tr` | Switch the desktop and terminal language. |
| `/manual` · `/auto` · `/handsfree` | Set project permissions. Auto is the default. |
| `/plan goal` · `/grill-me goal` | Draft a plan or clarify requirements through questions. |
| `/agent task` · `/go` | Run a task or implement the previous plan. |
| `/team goal` | Assign development, test proposals and review to separate agents. |
| `/review src/main.py` | Get two independent reviews of a file. |
| `/web topic` | Research a topic in project context. The agent can also search during regular tasks. |
| `/tasks` · `/attach` · `/takeover` | List tasks, watch a running task or take control from the terminal. |
| `/resume` · `/continue` | Open a saved session or continue an interrupted task. |
| `/git diff` · `/undo` | Inspect changes or restore the last backed-up file edit. |

> [!TIP]
> Start with `/manual`. The `/handsfree` setting persists for the project. Commands run with your Windows account’s permissions. `/undo` cannot reverse the side effects of terminal commands.

### Data and privacy

Local scans calculate file statistics on your computer. Agent tasks may send prompts, file contents and tool output to the connected model. Web searches send queries to the search provider. Keep credentials and private URLs out of your prompts and project files.

Session data lives under `%LOCALAPPDATA%\GCodeUltra`. Windows DPAPI protects task commands and output. Project paths, timestamps and status fields remain readable.

<a id="help"></a>
<a id="yardim"></a>
## Troubleshooting

| Symptom | What to check |
| --- | --- |
| `gcu` is unavailable | Reopen the terminal. For a default installation, try `& "$env:LOCALAPPDATA\Programs\GCodeUltra\gcu.exe" --version` in PowerShell. |
| The tunnel is offline | Run `gcu cloud session`. Once the model is ready, run `gcu cloud connect` followed by `gcu status`. |
| The credit check fails | Check the account in the separate Chrome profile and the project’s billing account. Verify the balance before switching to paid mode. |
| No Spot capacity is available | Run `gcu cloud cancel` in another terminal, then check session status for outstanding requests. |

## Development

[Download the 1.1.0 source ZIP](https://github.com/TXZI99/GCodeUltra/releases/download/v1.1.0/GCodeUltra-source.zip) or clone this repository.

On Windows x64 with Python 3.12, run these commands from the cloned repository.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests
.\.venv\Scripts\python.exe desktop.py --self-test
.\.venv\Scripts\python.exe desktop.py
```

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Uninstalling](docs/UNINSTALL.md) · [Packaging and advanced usage](docs/operations.md) — these guides are in Turkish.

## License and attribution

GCodeUltra includes components adapted from [HacxGPT-CLI](https://github.com/HacxGPT-Official/HacxGPT-CLI). The adaptations are shared for noncommercial use under [CC BY-NC-SA 4.0](LICENSE). See the [original license](third_party/HacxGPT-LICENSE.txt) and [third-party notices](third_party/). Check each model’s license before use.
