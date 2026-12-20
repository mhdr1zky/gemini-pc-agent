with promt
Perbaiki repository `gemini-pc-agent` secara menyeluruh berdasarkan kendala nyata yang ditemukan saat integrasi dengan **Gemini Web Custom Apps (Connectors)** via Tailscale Funnel (`https://<host>.ts.net/mcp`) dan OAuth 2.1.

### Latar belakang & masalah yang harus diperbaiki
1. **Windows ACL / file permission lock pada OAuth store (`oauth_server.py`)**
   - `restrict_file_permissions` pada `OAUTH_PASSWORD_FILE` dan `OAUTH_STORE_FILE` sempat menyebabkan `PermissionDenied` di Windows sehingga `oauth_store.json` gagal dibaca/ditulis.
   - Perbaiki agar manajemen izin file di Windows aman, idempoten, dan tidak mengunci file dari user/proses pemiliknya sendiri (sertakan fallback + logging jelas jika ACL gagal diterapkan, jangan gagal diam-diam).

2. **Strict exact-match `redirect_uri` pada Gemini Web per-sesi (`oauth_server.py`)**
   - Gemini Web mengirim `redirect_uri` dinamis dengan tanda hubung dan suffix sesi, misalnya:
     `https://oauth-redirect.googleusercontent.com/r/user_bound_custom-mcp-<session_id>`
   - Akibatnya registrasi awal dengan `https://oauth-redirect.googleusercontent.com/r/user_bound_custom_mcp` memicu `Invalid Redirect URI` (`redirect_uri does not match the registered client`).
   - Perbaiki validasi `redirect_uri` (dan/atau DCR `POST /oauth/register`) agar tetap fail-closed untuk host/skema resmi Google OAuth redirect (`https://oauth-redirect.googleusercontent.com/r/...` atau `/a/...`), namun mendukung pola suffix sesi `user_bound_custom-mcp-` secara aman dan terdokumentasi (bukan wildcard terbuka ke domain sembarang).

3. **Penolakan akses tool akibat `config.json` / `security` policy (`server.py`, `config.example.json`, `security.py`)**
   - Walaupun `initialize` dan `ListToolsRequest` sudah `200`, pemanggilan tool bisa gagal/"tidak memiliki akses" karena:
     - `security.default_policy` default-nya `"deny"` dengan `tool_policy: {}` kosong.
     - `security.access_scope.mode` default-nya `"project"` (yang juga memblokir resource/tool di luar scope).
     - `security.require_approval: true` dengan `approval_timeout_seconds: 8` bisa membuat request dari Gemini Web timeout sebelum sempat di-approve.
   - Perbaiki struktur konfigurasi, dokumentasi, dan pesan error/audit log agar jelas membedakan:
     - `401/403` OAuth (`scope` / `resource` / token)
     - `policy_denied` (`default_policy` / `tool_policy`)
     - `access_scope` (`full` / `project` / `app` / `combined`)
     - approval timeout.

4. **Hot-reload / deteksi perubahan konfigurasi & proses (`server.py`, `config`)**
   - Pastikan perubahan `config.json` terlihat jelas di log startup/request (dan hindari kebingungan akibat proses lama yang masih memegang port `8767`).
   - Tambahkan validasi skema `config.json` saat startup (misalnya mendeteksi salah letak key seperti `access_scope` di luar `security`).

5. **Atomic JSON write & diagnostik (`oauth_server.py`)**
   - Pastikan `_write_json_atomic` tidak menelan error secara diam-diam, menangani lock/replace di Windows dengan aman, dan mencatat path aktual store (`oauth_store.json`) saat startup.

### Kriteria selesai (Acceptance Criteria)
- `POST /oauth/register` dan alur authorize/token Gemini Web bekerja tanpa edit manual `oauth_store.json` tiap sesi.
- `oauth_store.json` bisa dibaca/ditulis normal di Windows tanpa `PermissionDenied`.
- Dokumentasi `config.example.json` dan README/docs menjelaskan perbedaan mode aman (`default_policy: "deny"`, `access_scope.mode: "project"`) vs mode uji coba lokal, serta cara restart proses di port `8767`.
- Sertakan unit/integration test (khususnya untuk validasi `redirect_uri` Gemini Web, atomic write store di Windows/tempdir, dan evaluasi `default_policy` + `access_scope`).
- Jangan melemahkan keamanan secara global (tetap pertahankan PKCE S256, `path_denylist`, `command_denylist_regex`, dan sanitasi output).

### with auto
fix-win11-run.py
