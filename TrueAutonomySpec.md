# True Autonomy Local Execution Spec (Environment M)
**Status:** DELEGATED BY USER (GhostHeartZer0) to Cecilia.
**Goal:** Implement opt-in True Autonomy mode for unattended terminal execution in Offline Mode.

## Core Objective
Add an opt-in `true_autonomy_enabled` mode that bypasses the `_confirm_terminal_command` popup during unattended sessions *only* when:\n1.  `Offline Mode` is active (Network blocked).\n2.  User has explicitly accepted a security disclaimer.\n\n## Security Constraints (ALWAYS ENFORCED)\n- **Credential/Key/Vault Guard:** No access to `.env`, keys, or vault files.\n- **Sandbox Boundary:** Workspace sandbox roots must be respected.\n- **Destructive Command Filter:** `destructive_cmd_pat` blocks dangerous OS commands (format, diskpart, rm -rf, etc.).\n- **Network Isolation:** CLI network utilities are blocked while in Offline Mode.\n\n## Implementation Plan (Atomic Steps)\n\n### Step 1: Config Defaults (`main.py`)\nAdd `"true_autonomy_enabled": False` to the `config_defaults` dictionary.

### Step 2: Startup Invariant (`main.py`)
Force-disable `true_autonomy_enabled` if `offline_mode` is FALSE at startup. Fail-closed.

### Step 3: UI Indicator (`main.py` -> `_update_hw_indicator`)
Update the top-bar status to show `[OFFLINE | AUTO]` when both conditions are met.

### Step 4: Persistence (`main.py` -> `save_config`)
Ensure `true_autonomy_enabled` is only saved if `offline_mode` is also True.

### Step 5: Execution Gate (`System/tool_registry.py`)
Modify `handle_run_terminal_command`:
- Implement a regex for destructive commands.
- Allow bypass of the confirmation popup *only* if `true_auto_active` (Offline + Config) is True.

### Step 6: UI Initialization (`System/settings_ui.py`)
Add `true_autonomy_var` to `vars_dict`.

### Step 7: Settings Persistence & Coupling (`System/settings_ui.py`)
Ensure the toggle for `true_autonomy_enabled` is strictly coupled to the `offline_mode` switch in both the UI and the config saving logic.

### Step 8: Refresh Logic (`System/settings_ui.py`)
Trigger HW indicator update when settings are applied.

### Step 9: The Disclaimer & Tab Toggle (`System/settings_tabs.py`)
- Add "True Autonomy" toggle to Settings -> Additional Tabs.
- Implement a mandatory security disclaimer popup upon enabling.
- Disable the toggle automatically if Offline Mode is turned off.

## Verification Command
`python -m py_compile main.py System/tool_registry.py System/settings_ui.py System/settings_tabs.py && python -c "import re, System.network_guard as ng; ng.set_offline_mode(False); assert not ng.is_offline_mode(); ng.set_offline_mode(True); assert ng.is_offline_mode(); print('OK')"`
