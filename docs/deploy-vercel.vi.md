# Triển khai trên Vercel

Gốc repo triển khai portal demo tổng hợp qua `api/index.py`; runtime `@vercel/python` của Vercel nạp tệp này dưới dạng ứng dụng WSGI. Dự án khởi tạo bằng `lvt-honor init` dùng cùng điểm nhập `api/index.py`.

## 1. Khởi tạo và nhập dữ liệu cục bộ

```bash
lvt-honor init my-awards --non-interactive
cd my-awards
lvt-honor import results.json --competition demo-a --year 2027 --dry-run
lvt-honor import results.json --competition demo-a --year 2027 --replace
```

Cấu hình scaffold có sẵn phiên bản `2027` với `"upcoming": true` (cùng các phiên bản 2025 lưu trữ). Giữ tệp nguồn (CSV/Excel/JSON) trong repo và tạo lại `data/<slug>.db` lúc build; xem [Kế hoạch mùa giải](season-rollout.md).

## Cách DB demo được dựng (không có tệp nhị phân trong git)

`data/honor-demo.db` **không được commit** — `.gitignore` bỏ qua `data/*.db` và `**/data/*.db`. Tệp `vercel.json` ở gốc đặt:

```json
"buildCommand": "python3 scripts/prepare_demo_db.py"
```

Tệp `requirements.txt` ở gốc là bản sao tám phụ thuộc bên thứ ba trong `pyproject.toml` (giữ hai tệp đồng bộ). Bước static build của Vercel nhận diện tệp này, cài các gói vào `.vercel_python_packages` bằng `uv pip install`, và đặt `PYTHONPATH` trước khi chạy lệnh build — nhờ đó `python3` import được toolkit lúc build mà không cần tự cài gì. `pyproject.toml` vẫn là manifest để `@vercel/python` đóng gói runtime của hàm. `scripts/prepare_demo_db.py` chiếu dữ liệu JSON tổng hợp đã commit (`examples/demo-honor/data/demo-2025.json` và `demo-teams-2025.json`) vào `data/honor-demo.db` theo ngữ nghĩa replace, rồi kiểm tra đúng số đếm before/deleted/inserted/after và thoát mã khác 0 nếu lệch. `includeFiles` của Vercel đóng gói `data/**` vừa tạo vào hàm serverless.

- **Kiểm chứng cục bộ**: `python scripts/prepare_demo_db.py` dựng lại DB từ JSON trên bản checkout sạch; `--dry-run` chỉ in số đếm dự kiến, không ghi đĩa.
- **Không có `.vercelignore`**: repo dựa vào `.gitignore` cho tệp DB cục bộ; cố ý không tạo `.vercelignore` để mẫu `data/**` trong `includeFiles` vẫn lấy được DB sinh ra ở bước build.
- **Dự án scaffold**: thêm `buildCommand` riêng chạy `lvt-honor import <nguồn.json> --competition <id> --year <năm> --replace` trước khi đóng gói hàm, hoặc chạy import từ artifact CI. Không bao giờ commit DB sinh ra. Với đợt triển khai lớn, thay SQLite bằng DB được host; công cụ truy vấn nhận `db_path`, nên bộ chuyển đổi connection pool là thay đổi nhỏ.

## 2. Triển khai

Commit + push trước; chỉ triển khai từ commit sạch đã push (không dùng zip cũ hay cây làm việc bẩn):

```bash
npm i -g vercel
vercel deploy
```

Đặt biến môi trường trong bảng điều khiển Vercel:

| Biến | Mục đích |
|------|---------|
| `PUBLIC_BASE_URL` | Origin của bạn, dạng `https://<project>.vercel.app` |
| `FORCE_HSTS` | `1` (Vercel đảm nhận đầu cuối TLS) |
| `ADMIN_PASSWORD` | Bắt buộc khi `admin.enabled: true`; mở khoá `/login` |
| `SECRET_KEY` | Chuỗi bí mật ngẫu nhiên ký cookie phiên, tối thiểu 32 byte |
| `HONOR_ENV` | Tùy chọn; trên Vercel `VERCEL_ENV=production` đã tự chọn chế độ production |

**Chốt chặn khởi động (boot guard)**: khi `HONOR_ENV=production` (hoặc `VERCEL_ENV=production`, như trên Vercel), ứng dụng từ chối khởi động nếu `admin.enabled` bật mà `ADMIN_PASSWORD`/`SECRET_KEY` thiếu, là giá trị mẫu, hoặc ngắn hơn 32 byte. Hãy đặt cả hai bí mật, hoặc đặt `admin.enabled: false`. Ở chế độ phát triển cục bộ, các vấn đề tương tự được ghi log cảnh báo lúc khởi động.

## 3. Xác minh

```bash
curl https://<project>.vercel.app/health
# → {"ok":true}
```

Sau đó mở `/` (phải thấy banner "sắp diễn ra" của phiên bản 2027 từ `upcoming_editions`), `/search`, `/hall-of-fame`, `/teams`, và `/login`.

## Ghi chú

- **Bề mặt quản trị**: `/login` bảo vệ `/admin` và `/api/admin/*` bằng xác thực session tích hợp (`ADMIN_PASSWORD` + cookie ký bằng `SECRET_KEY`), giới hạn tần suất đăng nhập, token CSRF và nhật ký kiểm toán. Boot guard production ngăn triển khai với mặc định không an toàn. Allowlist qua reverse proxy hoặc bảo vệ triển khai của Vercel vẫn là lớp phòng thủ tùy chọn; `admin.enabled: false` tắt hoàn toàn bề mặt ghi.
- **Cold start**: yêu cầu đầu tiên sau một khoảng nhàn rỗi sẽ kích hoạt hàm serverless khởi động lại (~200ms). Endpoint `/health` không phụ thuộc thành phần nào nên phù hợp cho các lượt thăm dò nhanh.
