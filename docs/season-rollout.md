# Kế hoạch triển khai portal mùa mới

Checklist vận hành cho một mùa giải mới của LUONVUITUOI-HONOR ROLL. Làm tuần tự từ trên xuống; mỗi bước đều có lệnh kiểm chứng. Không bỏ qua `--dry-run`, sao lưu trước khi ghi, hay đối soát số đếm.

## Điều kiện tiên quyết trước khi nạp dữ liệu thật

Bản demo công khai trên Vercel chỉ dùng dữ liệu tổng hợp, với đăng nhập `admin` / `admin` công khai do chủ dự án quyết định. Trước khi nạp bất kỳ cohort thật nào, phải xử lý đủ các điều kiện sau (chi tiết ở [Demo-only deployment](deploy-vercel.md#demo-only-deployment) và [Bảo mật](security.md)):

- **Không dùng bản deploy Vercel kiểu demo cho dữ liệu thật**: trên Vercel, tệp dự án mà hàm không tiêu thụ vẫn được phục vụ tại đường dẫn repo. Đã kiểm chứng trực tiếp 2026-12-22: `/honor.config.json` và `/data/honor-demo.db` trả 200. Trước khi nạp dữ liệu thật, xác nhận `/honor.config.json`, `/data/<slug>.db`, `/docs/security.md`, `/scripts/*.py`, `/.github/workflows/*.yml` đều trả 404.
- **`SECRET_KEY` phải lấy từ môi trường**: khi bật cờ demo (`admin.allow_insecure_password: true`), giá trị trong config ký cookie quản trị; khóa đó công khai trong repo nên ai cũng giả được cookie quản trị (đã tái hiện trên bản live).
- **Hệ thống tệp của hàm Vercel chỉ đọc**: bảng `admin_activity` không được ghi và thao tác thêm/xoá của quản trị trả 500 trên Vercel (theo mã nguồn và tài liệu nền tảng; chưa tái hiện). Dùng Docker khi cần portal ghi được và có nhật ký kiểm toán.
- **Giới hạn đăng nhập tính theo từng instance hàm** trên Vercel: instance song song hoặc cold start bắt đầu lại từ 0.
- **Đặt `TRUST_PROXY_HEADERS` trong project Vercel**: nếu bỏ trống, mọi khách dùng chung một bucket giới hạn (và IP trong nhật ký là địa chỉ proxy).

## 0. Nguyên tắc cố định

- **Năm/mùa nằm trong config**, không hardcode năm, nhãn mùa hay danh sách học sinh vào code/seed. Đổi mùa = sửa `honor.config.json` (mục `editions[]`), roster JSON và nhãn cuộc thi; không sửa code.
- **Zero-leak**: không commit `.env`, khóa bí mật, DB thật, roster thật, hay ảnh chụp chứa thông tin thật. Demo/test chỉ dùng dữ liệu tổng hợp (`examples/demo-honor`, `lvt-honor seed`).
- **Không ghi đè DB khi chưa sao lưu**: luôn chạy `--dry-run`, sao lưu DB, rồi mới `--replace`; kiểm tra đúng số đếm trước/sau.
- **DB demo là tệp đã commit, DB thật thì không**: `data/honor-demo.db` được track có chủ đích (dù `.gitignore` bỏ qua `data/*.db` và `**/data/*.db`), được dựng lại cục bộ từ JSON tổng hợp bằng `scripts/prepare_demo_db.py`; `vercel.json` không có `buildCommand`. Không bao giờ commit DB dữ liệu thật — tạo cục bộ hoặc trong CI.
- **Không deploy cây bẩn**: commit + push trước; không deploy zip cũ hay working tree chưa commit.

## 1. Scaffold và cấu hình

```bash
lvt-honor init ./portal-mua-2027 --name "TÊN MÙA 2027" --slug ten-mua-2027 --locale vi --non-interactive
cd portal-mua-2027
```

Sửa `honor.config.json`:

- `project`: tên, slug, locale, tagline, branding.
- `competitions[]`: cuộc thi, môn (`subjects`), huy chương (`medals`), `candidate_field`.
- `editions[]`: thêm phiên bản mới (ví dụ 2027) với `"upcoming": true`; giữ các phiên bản cũ (editions tích lũy). Nhãn ví dụ: `"Năm học 2026-2027 - Demo Olympiad A"`.
- `medals` / `team_awards`: registry huy chương và giải đội.
- `data_mapping`: ánh xạ tiêu đề cột nguồn.
- `admin.enabled` / `auth_mode`: bật/tắt bề mặt quản trị.

Kiểm tra config và schema:

```bash
python -c "from luonvuitoi_honor.config import load_config; c=load_config('honor.config.json'); print([(e.competition_id, e.year, e.upcoming) for e in c.editions])"
# Chỉ khi làm việc trong repo toolkit và sửa models.py:
python scripts/export_schema.py
pytest packages/core/tests/test_ui_locale_schema.py -k schema_in_sync
```

Scaffold mặc định có sẵn phiên bản `2027` với `upcoming: true` (cùng 2025 lưu trữ) và demo gốc `examples/demo-honor` cũng vậy — bạn chỉ cần sửa nhãn/năm cho phù hợp.

## 2. Phiên bản / mùa giải

- `editions[]` khai báo `(competition_id, year)` duy nhất cho mỗi cuộc thi và mỗi năm.
- Khi kết quả chưa công bố: khai báo phiên bản với `"upcoming": true`; UI hiển thị banner "sắp diễn ra" (`upcoming_editions`) và facet năm có năm mới.
- Khi kết quả đã công bố: đặt `"upcoming": false` (hoặc bỏ cờ) rồi mới import dữ liệu để banner không còn hiển thị.
- Không đổi năm trong code; rollover là thay đổi config-only.

Kiểm chứng UI:

```bash
lvt-honor dev   # mở http://127.0.0.1:5000
```

Banner phải liệt kê nhãn phiên bản 2027; bộ lọc năm phải có 2027.

## 3. Roster / import idempotent

Chuẩn bị tệp JSON/CSV/Excel kết quả (chỉ dữ liệu được phép). Luôn chạy `--dry-run` trước:

```bash
lvt-honor import roster-2027.json --competition demo-a --year 2027 --dry-run
# → DRY-RUN edition demo-a 2027: before=<n> to_insert=<k> skipped=<s> after=<n+k> (replace=false)
```

Sao lưu DB trước khi ghi (bắt buộc):

```bash
cp data/ten-mua-2027.db data/ten-mua-2027.db.$(date +%Y%m%d-%H%M%S).bak
```

Import lần đầu (append) hoặc thay thế phiên bản:

```bash
lvt-honor import roster-2027.json --competition demo-a --year 2027 --replace
```

Lệnh in số đếm chính xác:

```text
edition demo-a 2027: before=<n> deleted=<n> inserted=<k> skipped=<s> after=<k>
```

- `deleted` phải bằng `before`; `after` phải bằng `inserted`. Lệnh tự thoát mã khác 0 nếu lệch.
- **Idempotency**: chạy lại đúng lệnh `--replace` lần nữa phải cho `before == deleted == inserted == after` và không có bản ghi trùng.
- Nếu không dùng `--replace`, import là cộng dồn (append) — chỉ dùng để bổ sung.

Teams (nếu có):

```bash
lvt-honor import-teams teams-2027.json --competition demo-a --year 2027 --replace
# in: edition demo-a 2027: before=<n> deleted=<n> inserted=<k> skipped=<s> after=<k>
```

Khôi phục khi có sự cố:

```bash
cp data/ten-mua-2027.db.<timestamp>.bak data/ten-mua-2027.db
```

## 4. Biến môi trường / bí mật / quản trị

```bash
cp .env.example .env
```

Điền:

- `ADMIN_PASSWORD`: mật khẩu mạnh; nếu bỏ trống trong khi `admin.enabled: true`, đăng nhập quản trị bị khoá.
- `SECRET_KEY`: chuỗi ngẫu nhiên tối thiểu 32 byte (ký cookie phiên). Ví dụ tạo: `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
- `HONOR_ENV`: đặt `production` trên môi trường thật (Vercel tự suy ra production từ `VERCEL_ENV=production`). Chế độ `development` chỉ dùng cục bộ.
- `PUBLIC_BASE_URL`, `ALLOWED_ORIGINS`, `FORCE_HSTS`, `TRUST_PROXY_HEADERS`: đặt theo môi trường thật.
- `ADMIN_LOGIN_MAX_ATTEMPTS`, `ADMIN_LOGIN_LOCKOUT_SECONDS`: giữ mặc định 5 / 60 trừ khi có lý do riêng.
- Nếu không dùng quản trị: đặt `admin.enabled: false`.

**Boot guard**:

- `HONOR_ENV=production` (hoặc `VERCEL_ENV=production`): ứng dụng ném `RuntimeError` và từ chối khởi động nếu `admin.enabled: true` và `ADMIN_PASSWORD`/`SECRET_KEY` thiếu, là giá trị mẫu (`change-me...`), hoặc `SECRET_KEY` ngắn hơn 32 byte; cũng từ chối khi bật debug (`FLASK_DEBUG`/`HONOR_DEBUG`/`DEBUG`).
- Development: cùng vấn đề đó chỉ ghi cảnh báo log (`Insecure development default...`) để làm việc cục bộ.
- `HONOR_ENV` không hợp lệ → fail closed (không khởi động).

## 5. Build / deploy / rollback

Chạy gate trước khi commit:

```bash
pytest -ra --tb=short
ruff check packages scripts
ruff format --check packages scripts
mypy
mkdocs build --strict
```

Commit + push commit sạch rồi triển khai:

```bash
git push origin main
vercel deploy --prod
```

- **Vercel**: `vercel.json` không đặt `buildCommand`; `data/honor-demo.db` đã commit sẵn (dựng lại cục bộ từ `examples/demo-honor/data/*.json` bằng `scripts/prepare_demo_db.py`) và được `includeFiles` đóng gói qua mẫu `data/**` vào hàm serverless. DB dữ liệu thật không commit — tạo cục bộ/CI rồi đóng gói (hoặc thêm `buildCommand` khi môi trường có Python).
- **Docker**: build `Dockerfile` với `wsgi.py`; truyền `ADMIN_PASSWORD`, `SECRET_KEY`, `HONOR_ENV=production` qua môi trường container; mount `honor.config.json` + `data/` (DB được tạo trong quá trình deploy/import, không commit).
- **Rollback**: quay lại commit đã push trước đó trên Vercel, hoặc khôi phục bản sao lưu DB ở mục 3.

Smoke test:

```bash
curl -fsS https://<domain>/health
# → {"ok":true}
```

## 6. Xác minh sau deploy (browser thật)

Chụp và kiểm tra bằng Playwright (desktop 1440px + mobile 390px, cả VI và EN):

- `/`: banner phiên bản 2027 sắp diễn ra (trước khi có dữ liệu); sau khi import + bỏ `upcoming`, bộ lọc năm 2027 hiển thị dữ liệu.
- `/search`: tìm tên có dấu tiếng Việt (`Đ`, `đ`, dấu sắc/huyền/nặng) đúng kết quả.
- `/hall-of-fame`, `/teams`: dữ liệu đúng phiên bản, không vỡ layout.
- `/login` → `/admin`: đăng nhập bằng `ADMIN_PASSWORD`, thêm/xoá thử trên dữ liệu tổng hợp; kiểm tra CSRF và lockout.
- Tải PNG card: tên học sinh có dấu hiển thị đúng trên canvas; tên tệp tải xuống (client-side `a.download`) giữ dấu tiếng Việt; không có lỗi console/CSP; không tràn ngang.
- Kiểm tra HTTP header bảo mật (CSP nonce, `X-Content-Type-Options`, `X-Frame-Options`, HSTS khi bật).

## 7. Bài học được mã hoá

- Năm/mùa là config-only: editions tích lũy + cờ `upcoming`.
- DB demo `data/honor-demo.db` là tệp commit có chủ đích, dựng lại cục bộ từ JSON bằng `scripts/prepare_demo_db.py`; DB dữ liệu thật không bao giờ vào git.
- Import: `--dry-run` trước, sao lưu trước `--replace`, đối soát `before/deleted/inserted/skipped/after` và chạy lại để xác nhận idempotent.
- Boot guard: production fail-fast khi thiếu/yếu bí mật quản trị; development cảnh báo rõ.
- Deploy từ commit đã push; không zip cũ, không cây bẩn.
- Unicode: nếu thêm route tải tệp phía server, dùng `Content-Disposition` RFC 5987 (`filename="ascii-fallback"` + `filename*=UTF-8''...`) và test `Đ/đ`; PNG card hiện là tải phía client (canvas + `a.download`).
- Không dữ liệu thật trong repo/demo/test.
