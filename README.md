# OCR Mistral API

Batch OCR pipeline: ném hàng loạt PDF vào `input/` → mỗi file trở thành một file `.txt` (Markdown) trong `output/`, dùng [Mistral OCR API](https://docs.mistral.ai/capabilities/document/).

No self-hosted render/crop/OCR. PDF được gửi thẳng lên Mistral, kết quả từng trang trả về dạng Markdown, giữ nguyên công thức Toán/Lý/Hóa và layout.

---

## Tính năng

- 📄 **Nhận PDF trực tiếp** — upload `purpose="ocr"` → signed URL → gọi `/v1/ocr` → ghép Markdown các trang.
- ⏭️ **Skip tự động** — PDF đã có file `.txt` trong `output/` sẽ bị bỏ qua (resume/batch lại an toàn).
- 🧹 **Cleanup tự động** — xóa file đã upload khỏi Mistral sau mỗi lần xử lý (trong `finally`, kể cả khi lỗi).
- 🛡️ **Cách ly lỗi per-file** — 1 file lỗi không chặn cả batch; file lỗi được dời sang `failed/`.
- 📊 **Theo dõi quota** — in ra header rate-limit (`ratelimit-remaining-*`) sau mỗi file.
- 🧷 **Marker trang** — `===== PAGE N =====` trước mỗi trang để debug.
- 🔤 **Giữ nguyên Markdown** — không strip Markdown, không phá công thức.

---

## Cấu trúc dự án

```
ocr-mistral-api/
├── input/          ← ném PDF vào đây
├── output/         ← mỗi PDF → 1 file .txt (Markdown, có marker trang)
├── failed/         ← PDF lỗi bị dời vào đây
├── .env            ← API key + model (KHÔNG commit lên git)
├── .gitignore
├── README.md
├── requirements.txt
└── main.py         ← pipeline chính
```

---

## Cài đặt

Python 3.9+.

```bash
# 1) Cài dependencies
pip install -r requirements.txt

# 2) Tạo file .env từ mẫu
# Mở .env và điền API key của bạn
```

### Cấu hình `.env`

| Biến | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| `MISTRAL_API_KEY` | ✅ | – | API key của Mistral |
| `MISTRAL_OCR_MODEL` | ❌ | `mistral-ocr-latest` | Model OCR dùng để xử lý |

`MISTRAL_OCR_MODEL` hiện đang trỏ tới `mistral-ocr-latest` (alias của OCR 4 / 4-1). Có thể chỉnh để dùng model khác, ví dụ `mistral-ocr-3` hay `mistral-ocr-4-0`.

> ⚠️ **Lưu ý quan trọng về biến môi trường:** script gọi `load_dotenv(..., override=True)` vì `python-dotenv` **mặc định không ghi đè** biến môi trường đã có sẵn. Nếu máy bạn đã set `MISTRAL_API_KEY` (key cũ/stale) trước đó mà không có `override=True`, chương trình sẽ đọc **nhầm key cũ** và bị lỗi `401 Invalid API Key`. Nếu vì lý do nào đó bạn muốn ưu tiên biến môi trường của shell, bỏ cờ `override=True` trong `main.py`.

---

## Cách dùng

```bash
python main.py
```

1. Bỏ các file `.pdf` vào thư mục `input/`.
2. Chạy `python main.py`.
3. Kết quả xuất ra `output/<tên_pdf>.txt`.

Muốn **ép chạy lại** một file đã xử lý: xóa file `.txt` tương ứng trong `output/` rồi chạy lại.

Ví dụ tên file: `de_toan_01.pdf` → `output/de_toan_01.txt`.

---

## Vòng đời pipeline (mỗi PDF)

```
input/<file>.pdf
    │
    ├── đã có output/<file>.txt ? ─────► [skip]
    ▼
files.upload(purpose="ocr")
    ▼
files.get_signed_url()  ──► signed URL
    ▼
POST /v1/ocr  { document: { type:"document_url", document_url: <url> } }
    ▼
response.pages[].markdown
    ▼
ghép + chèn "===== PAGE N ====="
    ▼
output/<file>.txt
    ▼
files.delete()  (luôn thực hiện)
```

---

## Về quota & header rate-limit

Sau mỗi file thành công, script in dòng:

```
-> rate-limit: ratelimit-limit-ocr-pages-minute=625, ratelimit-remaining-ocr-pages-minute=505, ratelimit-ocr-pages-query-cost=120
```

Các header được đọc từ response của `/v1/ocr`:

| Header | Ý nghĩa |
|---|---|
| `ratelimit-limit-ocr-pages-minute` | Tổng số **trang** được phép dùng trong 1 phút (ví dụ `625`) |
| `ratelimit-remaining-ocr-pages-minute` | Số **trang còn lại** trong khung phút hiện tại |
| `ratelimit-ocr-pages-query-cost` | Số **trang** mà request này vừa tiêu (chi phí 1 PDF) |

Script chủ động bắt **tất cả** header có tiền tố `x-ratelimit` (không khai cứng tên), nên nếu Mistral đổi tên sau này thì vẫn tự in ra được.

> 💡 Nếu bạn chạy batch lớn và vượt quota 1 phút, Mistral có thể trả lỗi **429/502** cho những file thừa. Đây là điểm cần xử lý thêm (auto-throttle chờ reset) nếu bạn hay xử lý nhiều file cùng lúc.

---

## Kết quả ghi nhận khi chạy thật (6 file, 706 trang)

```
Found 6 PDF(s). Model: mistral-ocr-latest
[ocr ] fa25-re.5553.pdf    → 25170 chars, 120 pages | remaining=505
[ocr ] sp-2024-re.1723.pdf →  9957 chars, 106 pages | remaining=399
[ocr ] sp26-re.6321.pdf    → 36607 chars, 120 pages | remaining=279
[ocr ] su25-re.4569.pdf    → 29687 chars, 120 pages | remaining=159
[ocr ] su26-fe.6915.pdf    → 33911 chars, 120 pages | remaining=43
[ocr ] su26-re.7141.pdf    → 23729 chars, 120 pages | remaining=0
Done. ok=6 skipped=0 failed=0
```

---

## Xử lý sự cố thường gặp

| Lỗi | Nguyên nhân | Cách xử lý |
|---|---|---|
| `401 Invalid API Key` | Đọc nhầm key cũ từ biến môi trường (dotenv không override) | Đảm bảo dùng `load_dotenv(override=True)`, hoặc đúng key trong `.env` |
| `422` validation `document` | Request gửi `document` là string trần | Phải gửi dạng object: `{"type":"document_url","document_url":"<url>"}` (đã xử lý trong code) |
| `429 Too Many Requests` | Vượt quota trang/phút | Chờ hết khung phút rồi chạy lại (hoặc thêm auto-throttle) |
| `502 Bad Gateway` (Cloudflare) | Lỗi thoáng qua | Chạy lại, hoặc thêm retry |
| File PDF bị dời sang `failed/` | Lỗi khi OCR file đó | Xem thông báo lỗi in ra, sửa rồi chuyển file trở lại `input/` |

---

## Yêu cầu hệ thống

- Python 3.9 trở lên
- Dependencies: `mistralai`, `python-dotenv`, `httpx` (xem `requirements.txt`)
- Tài khoản Mistral có API key hợp lệ