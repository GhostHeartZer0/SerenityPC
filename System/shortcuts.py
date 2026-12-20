import os
import subprocess
import sys

def create_shortcut(target_exe, target_args, icon_path, working_dir, shortcut_name):
    """Creates a Windows Shortcut safely via PowerShell WScript.Shell COM with env-passed parameters."""
    ps_script = (
        '$ws = New-Object -ComObject WScript.Shell; '
        '$desk = $ws.SpecialFolders("Desktop"); '
        '$lnk = $ws.CreateShortcut((Join-Path $desk ($env:SR_LNK_NAME + ".lnk"))); '
        '$lnk.TargetPath = $env:SR_LNK_TARGET; '
        '$lnk.Arguments = $env:SR_LNK_ARGS; '
        '$lnk.IconLocation = $env:SR_LNK_ICON; '
        '$lnk.WorkingDirectory = $env:SR_LNK_CWD; '
        '$lnk.Save()'
    )
    env = dict(os.environ)
    env["SR_LNK_NAME"] = str(shortcut_name or "SerenityPC").replace("\\", "_").replace("/", "_")
    env["SR_LNK_TARGET"] = str(target_exe or "")
    env["SR_LNK_ARGS"] = str(target_args or "")
    env["SR_LNK_ICON"] = str(icon_path or "")
    env["SR_LNK_CWD"] = str(working_dir or "")
    try:
        subprocess.run(
            ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            env=env,
            check=True,
            capture_output=True,
            timeout=15,
        )
        print(f"  > [V] Desktop Shortcut Created: {shortcut_name}")
    except Exception as e:
        print(f"  > [!] Shortcut Failed: {e}")

def setup_shortcuts():
    print("\n--- Initializing SerenityPC Desktop Link ---")
    system_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(system_dir)
    
    python_exe = sys.executable
    import re
    pythonw_exe = re.sub(r'python\.exe$', 'pythonw.exe', python_exe, flags=re.IGNORECASE) if "python.exe" in python_exe.lower() else python_exe
    main_py_path = os.path.join(base_dir, "main.py")
    
    icon_path = os.path.join(system_dir, "serenity.ico")
    if not os.path.exists(icon_path):
        print(f"  > [!] Warning: Icon not found at {icon_path}")

    create_shortcut(
        target_exe=pythonw_exe,
        target_args=f'"{main_py_path}"',
        icon_path=icon_path,
        working_dir=base_dir,
        shortcut_name="SerenityPC"
    )

if __name__ == "__main__":
    setup_shortcuts()
