# Triển khai trên Vercel

Gốc repo triển khai portal demo tổng hợp qua `api/index.py`; runtime `@vercel/python` của Vercel nạp tệp này dưới dạng ứng dụng WSGI. Dự án khởi tạo bằng `lvt-honor init` dùng cùng điểm nhập `api/index.py`.

## 1. Khởi tạo và nhập dữ liệu cục bộ

```bash
lvt-honor init my-awards --non-interactive
cd my-awards
lvt-honor import results.json --competition demo-a --year 2027 --dry-run
lvt-honor import results.json --competition demo-a --year 2027 --replace
```

Cấu hình scaffold có sẵn phiên bản `2027` với `"upcoming": true` (cùng các phiên bản 2025 lưu trữ). Giữ tệp nguồn (CSV/Excel/JSON) trong repo và tạo lại `data/<slug>.db` mỗi khi dữ liệu thay đổi (commit DB demo tổng hợp, hoặc tạo lúc CI với dữ liệu thật); xem [Kế hoạch mùa giải](season-rollout.md).

## Cách tạo DB demo (tệp nhị phân được commit)

`data/honor-demo.db` **được commit** và đi kèm hàm qua mẫu `functions["api/index.py"].includeFiles` trong `vercel.json` (`data/**`). `vercel.json` không đặt `buildCommand`: container static build không có sẵn môi trường toolkit, nên Vercel không chạy Python lúc build mà chỉ đóng gói DB đã commit cùng mã nguồn toolkit. Hai tệp JSON tổng hợp (`examples/demo-honor/data/demo-2025.json` và `demo-teams-2025.json`) vẫn là nguồn chuẩn: sau khi sửa chúng, dựng lại DB cục bộ và commit tệp nhị phân mới:

```bash
python scripts/prepare_demo_db.py   # hoặc .venv/Scripts/python.exe trên Windows
```

`scripts/prepare_demo_db.py` chiếu dữ liệu JSON tổng hợp đã commit vào `data/honor-demo.db` theo ngữ nghĩa replace, rồi kiểm tra đúng số đếm before/deleted/inserted/after và thoát mã khác 0 nếu lệch. `.gitignore` vẫn bỏ qua `data/*.db` và `**/data/*.db` cho DB cục bộ/sinh tự động, nên `data/honor-demo.db` được track là tệp demo cố ý thêm bằng force; các tệp DB khác vẫn không vào git.

- **Kiểm chứng cục bộ**: `python scripts/prepare_demo_db.py` dựng lại DB đã track từ JSON trên bản checkout sạch; `--dry-run` chỉ in số đếm dự kiến, không ghi đĩa. Commit DB vừa dựng lại mỗi khi JSON demo thay đổi.
- **Không có `.vercelignore`**: repo dựa vào `.gitignore` cho tệp DB cục bộ; cố ý không tạo `.vercelignore` để mẫu `data/**` trong `includeFiles` vẫn lấy được `data/honor-demo.db` đã commit.
- **Dự án scaffold**: với đợt triển khai thật, hoặc thêm `buildCommand` (chỉ khi môi trường Python khả dụng) chạy `lvt-honor import <nguồn.json> --competition <id> --year <năm> --replace`, hoặc tạo DB cục bộ/CI rồi đóng gói. Không bao giờ commit DB dữ liệu thật — DB demo đã commit chỉ là dữ liệu tổng hợp. Với đợt triển khai lớn, thay SQLite bằng DB được host; công cụ truy vấn nhận `db_path`, nên bộ chuyển đổi connection pool là thay đổi nhỏ.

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

Sau đó mở `/`, `/search`, `/hall-of-fame`, `/teams`, và `/login`. Trên bản demo đã triển khai, các phiên bản 2027 có `"upcoming": false`, nên `/` hiển thị bảng vinh danh không kèm banner "sắp diễn ra" (banner đã được bỏ cho các phiên bản demo); dự án vừa scaffold vẫn có `"upcoming": true` và hiển thị banner cho tới khi bạn đặt lại thành `false`.

## Demo-only deployment

Bản triển khai Vercel ở gốc repo là **demo**: chỉ dữ liệu tổng hợp, với đăng nhập `admin` / `admin` công khai do chủ dự án quyết định. Nó giữ nguyên như hiện tại. Không nạp cohort thật lên một bản triển khai như vậy cho tới khi xử lý đủ mọi điều kiện dưới đây (xem thêm [Kế hoạch mùa giải](season-rollout.md)):

- **Tệp dự án được phục vụ tại đường dẫn repo.** Trên Vercel, tệp dự án mà hàm không tiêu thụ vẫn là output tĩnh. Đã kiểm chứng trực tiếp 2026-12-22: `/honor.config.json` và `/data/honor-demo.db` trả 200. Trước khi đưa bất kỳ dữ liệu thật nào vào — và với mọi portal chứa dữ liệu học sinh thật — `/honor.config.json`, `/data/<slug>.db`, `/docs/security.md`, `/scripts/*.py`, và `/.github/workflows/*.yml` đều phải trả 404. DB demo và config (mật khẩu + khóa ký) công khai trong repo theo quyết định của chủ dự án, chỉ cho demo tổng hợp này.
- **`SECRET_KEY` phải lấy từ biến môi trường.** Khi bật cờ demo (`admin.allow_insecure_password: true`), giá trị trong config ký cookie quản trị; giá trị này công khai trong repo, và cookie quản trị giả bỏ qua bước đăng nhập đã được tái hiện trên bản live. Đặt `SECRET_KEY` trong project Vercel sẽ ghi đè.
- **Hệ thống tệp của hàm Vercel chỉ đọc.** Bảng kiểm toán `admin_activity` không bao giờ ghi được và thao tác thêm/xoá của quản trị trả 500 trên Vercel (theo mã nguồn và tài liệu nền tảng; chưa tái hiện). Dùng bản triển khai Docker (volume ghi được) cho portal cần ghi quản trị và nhật ký kiểm toán.
- **Giới hạn đăng nhập tính theo từng instance hàm.** Bộ đếm lockout và fixed-window nằm trong một instance hàm serverless; instance song song hoặc cold start bắt đầu lại từ 0. Chống vét cạn xuyên instance cần kho đếm dùng chung.
- **Đặt `TRUST_PROXY_HEADERS` trong project Vercel.** Nếu thiếu, ProxyFix tắt, mọi khách dùng chung một bucket giới hạn (năm lần đăng nhập sai có thể khoá quản trị cho tất cả) và IP trong nhật ký là địa chỉ proxy.

Boot guard production ngăn triển khai với bí mật môi trường thiếu, là giá trị mẫu, hoặc quá ngắn, nhưng không bắt được cờ demo, `TRUST_PROXY_HEADERS` bị thiếu, hay các giới hạn hệ thống tệp Vercel ở trên; đó vẫn là trách nhiệm của người vận hành.

## Ghi chú

- **Bề mặt quản trị**: `/login` bảo vệ `/admin` và `/api/admin/*` bằng xác thực session tích hợp (`ADMIN_PASSWORD` + cookie ký bằng `SECRET_KEY`), giới hạn tần suất đăng nhập, token CSRF và nhật ký kiểm toán. Boot guard production ngăn triển khai với mặc định không an toàn. Allowlist qua reverse proxy hoặc bảo vệ triển khai của Vercel vẫn là lớp phòng thủ tùy chọn; `admin.enabled: false` tắt hoàn toàn bề mặt ghi.
- **Cold start**: yêu cầu đầu tiên sau một khoảng nhàn rỗi sẽ kích hoạt hàm serverless khởi động lại (~200ms). Endpoint `/health` không phụ thuộc thành phần nào nên phù hợp cho các lượt thăm dò nhanh.
