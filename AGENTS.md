# RepairDesk project conventions

These rules reflect the user's preferences and apply to future features and fixes.

- Keep this repository application-only: runnable code, required assets/data,
  configuration, tests, developer scripts and a concise operational README.
- Keep the Streamlit entry point in `app.py` thin. Put application modules under
  `repairdesk/`, styling in `assets/`, fixtures in `data/` and tests in `tests/`.
- Do not add assignment reports, Word/PDF documents, submission guides,
  contribution records, screenshots, generated evaluation results or export ZIPs
  to this project. Keep them in the sibling `../RepairDesk-Submission/` folder,
  or another explicitly requested location outside the repository.
- Export tools must reject paths inside this repository, including symlinks that
  resolve into it. Keep the source ZIP limited to application files.
- Keep product-facing branding as RepairDesk. Do not add group numbers, course
  names, assignment labels or assessment commentary to the interface.
- Preserve saved bookings in `.local-data/`. Tests must use isolated temporary
  databases and must not reset the running application's data.
- For a feature, change the relevant module, add meaningful tests for its behavior
  and update the operational README when needed. Keep scope focused.
- Keep paths, dependencies and server management compatible with Windows, macOS
  and Linux, including VMs. Do not hardcode personal machine paths.
- Run checks with the project's virtual-environment Python (`.venv/bin/python`
  on macOS/Linux; `.venv\Scripts\python.exe` on Windows). The main local server is managed
  by `scripts/local_server.py`; restart it after Python changes, and verify startup.
- Keep work local unless the user requests publication, commits or deployment.
