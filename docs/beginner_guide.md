# Beginner guide (Windows)

## A. Install the tools (one time)
1. **Python 3.11 or newer**: download from https://www.python.org/downloads/ . In the installer, **tick "Add python.exe to PATH"**, then Install.
2. **Git**: https://git-scm.com/download/win (accept the defaults).
3. Check: open **PowerShell** (Start menu -> type "PowerShell") and run `python --version` and `git --version`. Both must print a version.

## B. Extract and open the project
1. Right-click `dellivery-ndr.zip` -> **Extract All...** -> pick e.g. `C:\work`.
2. In PowerShell: `cd C:\work\dellivery-ndr` (if the zip made a folder inside a folder, `cd` into the one that contains `README.md`).

## C. Install and test
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1          # if it says "running scripts is disabled": run  Set-ExecutionPolicy -Scope Process Bypass  and retry
pip install -r requirements-dev.txt
python -m pytest -q                 # expect: 401 passed
python -m eval.run_eval             # expect: Outcome accuracy 100%
```

## D. Try it on your computer
```powershell
$env:EVAL_HOOKS="1"; $env:TMS_API_KEY="<your sandbox key>"; $env:TMS_BASE_URL="<your TMS sandbox URL>"
uvicorn app.main:app --port 8000
```
Open http://localhost:8000/console , press **Poll TMS**, click a row, open **Open customer chat**, and type a reply such as `tomorrow evening`, then `yes`.
Get a sandbox key: `python scripts/smoke_sandbox.py` (it creates one and prints the real response shapes; send me the output if anything looks wrong).

## E. Put it online (this is what the judges test)
1. **GitHub**: create a **public** repo (github.com -> New). Then in the project folder:
   ```powershell
   git init; git add .; git commit -m "Dellivery NDR Rescue"
   git branch -M main; git remote add origin https://github.com/<you>/<repo>.git; git push -u origin main
   ```
2. **Database**: on vercel.com create a free **Postgres** (Storage -> Create -> Neon/Postgres) and copy its connection URL.
3. **Vercel**: Add New -> Project -> import the GitHub repo. In *Environment Variables* add:
   `DATABASE_URL` (the Postgres URL), `TMS_API_KEY`, `TMS_BASE_URL`, `EVAL_HOOKS` = `1`, `CONSOLE_TOKEN` = any password you choose, and optionally `ANTHROPIC_API_KEY`. Deploy.
4. Open `https://<your-app>.vercel.app/health` (should show `"eval_hooks": true`) and `/console?token=<CONSOLE_TOKEN>`.
5. Submit the Vercel link and the GitHub link on the AccioJob page before **Sun 27 Dec, 11:59 PM IST**.
