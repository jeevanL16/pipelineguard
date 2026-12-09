# Gitleaks Setup (Windows) & Kali / Linux Verification Guide

This guide explains how to install **Gitleaks** on Windows 11, how to run full Linux verification (e.g., on Kali Linux or Ubuntu), and how to execute the automated verification script that writes Linux test evidence to `docs/linux_verification.md`.

---

## 1. Why 13 Tests Skip on a Clean Windows Host

From [docs/baseline_results.md](./baseline_results.md):

1. **`12` tests in `security/secrets/tests/test_scanner.py`** require the external `gitleaks` executable on `PATH` and skip when `shutil.which("gitleaks") is None`.
2. **`1` test in `security/artifacts/tests/test_artifact_hashing.py` (`test_unreadable_file_raises`)** uses POSIX `chmod 0o000` permissions and skips when `os.geteuid` is unavailable (Windows) or when executed as `root` (`os.geteuid() == 0`).

---

## 2. Installing Gitleaks on Windows (`v8.30.1`)

### Option A: Verified Archive Install (Recommended — Pinned SHA-256)

Run in **PowerShell 5.1+**:

```powershell
$version = "8.30.1"
$expectedSha256 = "d29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e"
$zipPath = "$env:TEMP\gitleaks_${version}_windows_x64.zip"
$installDir = "$env:LOCALAPPDATA\Programs\gitleaks"

Invoke-WebRequest `
  -Uri "https://github.com/gitleaks/gitleaks/releases/download/v${version}/gitleaks_${version}_windows_x64.zip" `
  -OutFile $zipPath

$actualSha256 = (Get-FileHash -Path $zipPath -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualSha256 -ne $expectedSha256) {
  throw "Checksum mismatch: expected $expectedSha256, got $actualSha256"
}

New-Item -ItemType Directory -Force -Path $installDir | Out-Null
Expand-Archive -Path $zipPath -DestinationPath $installDir -Force
Remove-Item -Force $zipPath

# Persist for current user PATH (open a new terminal afterward)
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($userPath -notlike "*$installDir*") {
  [Environment]::SetEnvironmentVariable("Path", "$userPath;$installDir", "User")
}
$env:Path = "$env:Path;$installDir"
gitleaks version
```

### Option B: Package Managers

```powershell
# Using WinGet
winget install Gitleaks.Gitleaks

# Or using Scoop
scoop install gitleaks
```

### Verify Windows Secret Tests After Install

Open a new terminal in the repository root and run:

```powershell
python -m pytest -rs -v security/secrets/tests --no-cov
```

Expected result with `gitleaks` on `PATH`: **35 passed, 0 skipped**.  
*(Note: `security/artifacts/tests/test_artifact_hashing.py::test_unreadable_file_raises` will still skip on Windows because NTFS does not enforce POSIX `chmod 0o000` permissions.)*

---

## 3. Kali Linux / Ubuntu Verification Steps

> **Important:** Run all commands below as a **non-root standard user** (`id -u` must not be `0`). If run as `root`, Linux allows reading `0o000` files and `test_unreadable_file_raises` will skip automatically.

### Step 1: Install System Packages & Gitleaks (`v8.30.1`)

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-pip curl tar git

GITLEAKS_VERSION="8.30.1"
EXPECTED_SHA256="551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb"
mkdir -p "$HOME/.local/bin"

curl -fsSL \
  "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz" \
  -o /tmp/gitleaks.tar.gz

echo "${EXPECTED_SHA256}  /tmp/gitleaks.tar.gz" | sha256sum -c -
tar -xzf /tmp/gitleaks.tar.gz -C "$HOME/.local/bin" gitleaks
rm -f /tmp/gitleaks.tar.gz
export PATH="$HOME/.local/bin:$PATH"
gitleaks version
```

*(Alternatively on Kali Linux if available via distro repo: `sudo apt-get install -y gitleaks`.)*

### Step 2: Create Python Environment & Install Dependencies

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
pip install -r security/workflow/requirements.txt -r security/workflow/requirements-dev.txt
pip install -r backend/requirements.txt
```

### Step 3: Run the Automated Linux Verification Script

Make the script executable (if needed) and run it:

```bash
chmod +x scripts/verify_linux.sh
./scripts/verify_linux.sh
```

What `scripts/verify_linux.sh` does:
1. Checks that it is running on Linux, as a non-root user (`id -u != 0`), with `gitleaks` available on `PATH`.
2. Runs the previously skipped suites explicitly (`security/secrets/tests/test_scanner.py` and `security/artifacts/tests/test_artifact_hashing.py::test_unreadable_file_raises`) and verifies **0 skips** and **0 failures**.
3. Runs the full `security/secrets/tests`, `security/artifacts/tests`, `security/workflow/tests`, `backend/tests`, and `scripts/check.sh`.
4. Writes a timestamped Markdown report directly to `docs/linux_verification.md` containing host details, exit codes, and test summaries.
