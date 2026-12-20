#!/usr/bin/env python3
"""Autofix script for gemini-pc-agent local OAuth & security config issues."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path


def backup_file(path: Path, dry_run: bool) -> None:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    bak = path.with_name(f"{path.name}.{stamp}.bak")
    if dry_run:
        print(f"[DRY-RUN] Backup {path.name} -> {bak.name}")
        return
    shutil.copy2(path, bak)
    print(f"[OK] Backup dibuat: {bak.name}")


def fix_oauth_server(repo_dir: Path, dry_run: bool) -> None:
    target = repo_dir / "oauth_server.py"
    if not target.exists():
        print(f"[SKIP] {target} tidak ditemukan.")
        return

    src = target.read_text(encoding="utf-8")
    updated = src

    # 1. Comment out Windows ACL calls that caused PermissionDenied
    patterns = [
        r"^(\s*)(pos\.restrict_file_permissions\(OAUTH_PASSWORD_FILE\))",
        r"^(\s*)(pos\.restrict_file_permissions\(OAUTH_STORE_FILE\))",
    ]
    for pat in patterns:
        updated = re.sub(pat, r"\1# \2  # autofix: Windows ACL lock", updated, flags=re.M)

    # 2. Add helper/support for Gemini Web session redirect_uri suffix if not present
    marker = "# AUTOFIX_GEMINI_REDIRECT_PATTERN"
    if marker not in updated:
        helper_code = (
            f"\n{marker}\n"
            "GEMINI_SESSION_REDIRECT_RE = re.compile(\n"
            '    r"^https://oauth-redirect\\.googleusercontent\\.com/[ra]/user_bound_custom[-_]mcp(?:-[A-Za-z0-9_-]+)?$"\n'
            ")\n"
        )
        # Insert after imports (after first `import re` or at top safely)
        if "import re\n" in updated:
            updated = updated.replace("import re\n", "import re\n" + helper_code, 1)
        else:
            updated = helper_code + updated

        # Hook into redirect URI validation helper if present
        hook_target = "def _is_valid_redirect_uri("
        if hook_target in updated:
            updated = re.sub(
                r"(def _is_valid_redirect_uri\([^\)]*\)\s*->\s*bool:\s*\n)",
                r"\1    if GEMINI_SESSION_REDIRECT_RE.match(uri.strip()):\n        return True\n",
                updated,
                count=1,
            )

    if updated == src:
        print("[OK] oauth_server.py sudah sesuai (tidak ada perubahan).")
        return

    backup_file(target, dry_run)
    if not dry_run:
        target.write_text(updated, encoding="utf-8")
    print("[OK] oauth_server.py diperbarui.")


def fix_config_json(repo_dir: Path, set_allow_policy: bool, scope_mode: str, dry_run: bool) -> None:
    target = repo_dir / "config.json"
    if not target.exists():
        print(f"[SKIP] {target} tidak ditemukan.")
        return

    data = json.loads(target.read_text(encoding="utf-8"))
    changed = False

    # Detect misplaced root access_scope
    if "access_scope" in data:
        print("[WARN] Ditemukan 'access_scope' di root config.json (seharusnya di bawah 'security').")
        misplaced = data.pop("access_scope")
        sec = data.setdefault("security", {})
        if "access_scope" not in sec and isinstance(misplaced, dict):
            sec["access_scope"] = misplaced
        changed = True

    sec = data.setdefault("security", {})
    access_scope = sec.setdefault("access_scope", {})

    if access_scope.get("mode") != scope_mode:
        access_scope["mode"] = scope_mode
        changed = True

    if set_allow_policy and sec.get("default_policy") != "allow":
        sec["default_policy"] = "allow"
        changed = True

    if not changed:
        print("[OK] config.json sudah sesuai.")
        return

    backup_file(target, dry_run)
    if not dry_run:
        target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] config.json diperbarui (security.access_scope.mode={scope_mode}, default_policy={sec.get('default_policy')}).")


def fix_oauth_store(repo_dir: Path, redirect_uri: str | None, dry_run: bool) -> None:
    target = repo_dir / "oauth_store.json"
    if not target.exists():
        print("[SKIP] oauth_store.json belum ada (akan dibuat saat POST /oauth/register).")
        return

    store = json.loads(target.read_text(encoding="utf-8"))
    clients = store.get("clients", {})
    if not isinstance(clients, dict) or not clients:
        print("[SKIP] Tidak ada client di oauth_store.json.")
        return

    changed = False
    junk = {"<REDIRECT_URI_ASLI>", "https://oauth-redirect.googleusercontent.com/r/user_bound_custom_mcp_..."}

    for cid, client in clients.items():
        uris = client.get("redirect_uris", [])
        if not isinstance(uris, list):
            continue
        cleaned = [u for u in uris if u not in junk and "ISI_DENGAN_KODE_ASLI" not in u]
        if redirect_uri and redirect_uri not in cleaned:
            cleaned.append(redirect_uri)
        # Deduplicate while preserving order
        dedup = list(dict.fromkeys(cleaned))
        if dedup != uris:
            client["redirect_uris"] = dedup
            changed = True
            print(f"[INFO] Update redirect_uris untuk client {cid}")

    if not changed:
        print("[OK] oauth_store.json sudah bersih.")
        return

    backup_file(target, dry_run)
    if not dry_run:
        target.write_text(json.dumps(store, indent=2) + "\n", encoding="utf-8")
    print("[OK] oauth_store.json diperbarui.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Autofix gemini-pc-agent OAuth & config.")
    parser.add_argument("--repo", default=".", help="Path ke folder gemini-pc-agent")
    parser.add_argument("--redirect-uri", default=None, help="Redirect URI sesi Gemini Web untuk ditambahkan ke oauth_store.json")
    parser.add_argument("--allow-policy", action="store_true", help="Set security.default_policy ke 'allow' (untuk uji lokal)")
    parser.add_argument("--scope-mode", default="full", choices=["full", "project", "app", "combined"], help="Nilai security.access_scope.mode")
    parser.add_argument("--dry-run", action="store_true", help="Tampilkan rencana perubahan tanpa menulis file")
    args = parser.parse_args()

    repo_dir = Path(args.repo).resolve()
    if not repo_dir.exists():
        print(f"[ERR] Folder tidak ditemukan: {repo_dir}", file=sys.stderr)
        return 1

    fix_oauth_server(repo_dir, args.dry_run)
    fix_config_json(repo_dir, args.allow_policy, args.scope_mode, args.dry_run)
    fix_oauth_store(repo_dir, args.redirect_uri, args.dry_run)

    print("\nSelesai. Langkah berikutnya:")
    print("1. Cek PID yang memegang port 8767 lalu restart `python server.py`.")
    print("2. Jika memakai --allow-policy untuk uji coba, kembalikan ke 'deny' setelah selesai.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
