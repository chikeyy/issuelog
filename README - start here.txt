IssueLog 1.0.0 - the change log writes itself before you issue
==============================================================

INSTALL (2 minutes)
1. You need pyRevit (free). If you don't have it, the installer opens its download page.
2. Double-click "Install IssueLog.bat".
3. Start Revit (or click pyRevit > Reload). A new "IssueLog" tab appears.

USE
- Save Issue ......... press it right after you issue drawings. Give it a name (e.g. "IFC Rev B").
- Change Log ......... press it before the next issue. It lists every change, sheet by sheet,
                       and can place revision clouds on one new revision. Running it again
                       replaces those clouds, it never doubles them.
- Report / Request ... send a bug report or ask for a feature. Your Revit version and the last
                       error are added for you.

Where issues are saved: next to the central model (workshared) or next to the model file.
Set one shared folder in config.json ("snapshot_folder") if your team prefers.

NO REVIT? Compare two PDF sets instead: double-click "Compare PDFs.bat" (needs Python 3).

UNINSTALL: double-click "Uninstall IssueLog.bat". Your saved issues and logs stay where they are.

Works with Revit 2023 and 2024 (tested). Revit 2025-2026: expected to work, not yet tested.
