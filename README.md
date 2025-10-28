# Scraper văn bản pháp luật 

Tool này thu thập văn bản pháp luật từ vanban.chinhphu.vn, tải file PDF đính kèm, trích xuất văn bản bằng OCR (Tesseract) và index toàn văn vào Elasticsearch để tìm kiếm.

## Cài đặt & Sử dụng

Mục này hướng dẫn từng bước để cài đặt môi trường và chạy pipeline trên máy local hoặc server đơn (không bàn tới kiến trúc production phân tán).

1) Yêu cầu cục bộ

- Python 3.9+
- Tesseract OCR (kèm model `vie.traineddata` hoặc cài thêm)
- Poppler (công cụ `pdftoppm` / `pdfimages` để chuyển PDF -> ảnh)
- Elasticsearch (có thể chạy local bằng Docker hoặc kết nối đến instance từ xa)

2) Thiết lập môi trường Python

```bash
# Tạo virtualenv
python -m venv .venv
source .venv/bin/activate

# Cài dependencies từ package project
pip install -e .
```

Nếu bạn dùng `uv` (https://github.com/astral-sh/uv), các bước tương đương:

```bash
# Cài uv (nếu chưa có)
pip install uv

# Tạo virtualenv và cài dependencies bằng uv
uv venv
uv pip install -e .

# Kích hoạt môi trường (nếu uv không tự kích hoạt)
source .venv/bin/activate
```

3) Biến môi trường (file `.env`)

Tạo file `.env` ở thư mục gốc với các biến tối thiểu sau:

```env
ELASTIC_URL=http://localhost:9200
ELASTIC_USERNAME=
ELASTIC_PASSWORD=
ELASTIC_INDEX=vanban_phapluat
ELASTIC_VERIFY_SSL=false
TESSERACT_CMD=/usr/local/bin/tesseract
POPPLER_PATH=/usr/local/bin
ELASTIC_TIMEOUT=60
```


5) Chạy (ví dụ chạy toàn bộ)

```bash
# Chạy pipeline mặc định (crawl, download, ocr, index)
python main.py
```

Các tuỳ chọn hữu ích:
- `--help` : trợ giúp
- `--pages N` : số trang danh sách để crawl
- `--pdfs M` : số PDF tối đa để tải/ xử lý
- `--no-details` : không truy cập trang chi tiết (cần khi chỉ cần metadata từ danh sách)
- `--create-index` : tạo/reset index Elasticsearch theo mapping trong project
- `--search "từ khóa"` : chạy tìm kiếm sample trên index

Ví dụ: crawl 3 trang và xử lý 8 PDF

```bash
python main.py --pages 3 --pdfs 8
```

6) Tạo index

Project có script hoặc chức năng để tạo index (flag `--create-index`). Nếu muốn thủ công, dùng API Elasticsearch với mapping trong `src/indexer/elasticsearch_indexer.py` hoặc file mapping JSON (nếu có).

Một quy trình cơ bản:

1. Gọi endpoint tạo index với settings và mappings.
2. Kiểm tra index đã tạo: `GET /_cat/indices?v` hoặc curl tới `${ELASTIC_URL}/${ELASTIC_INDEX}`.

7) Dữ liệu và cache

- `data/02_scraped/` : metadata đã crawl (JSON)
- `data/03_pdfs/` : PDF đã tải
- `data/04_ocr_cache/` : kết quả OCR (JSON)
- `data/05_processed/` : tài liệu đã gom metadata + full_text để index

8) Debug & logs

- Log được ghi vào `logs/` theo cấu hình logger trong project. Kiểm tra log khi có lỗi download/OCR/index.
- Để debug nhanh, chạy script với `--pages 1 --pdfs 1` để giảm phạm vi lỗi.
---

Phần còn lại của README tiếp tục với mô tả cấu trúc dự án, mapping, crawler và hướng dẫn phát triển.

## Mục lục (nhanh)

1. Yêu cầu
2. Cài đặt nhanh
3. Cấu hình
4. Chạy pipeline
5. Cấu trúc dự án
6. Mapping & cấu trúc index Elasticsearch
7. Cách hoạt động của crawler
8. Hướng dẫn phát triển / mở rộng
9. Khắc phục sự cố thường gặp

---

## 1) Yêu cầu

- Python 3.9+
- uv (package manager) - hoặc dùng venv + pip
- Tesseract OCR (cài thêm model tiếng Việt)
- Poppler (để chuyển PDF -> ảnh)
- Elasticsearch (7.x/8.x/9.x)
---

## 2) Cài đặt nhanh (local dev)

1. Tạo virtualenv và cài dependencies:

```bash
# Nếu dùng uv:
uv sync

# Hoặc dùng venv + pip:
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

2. Tạo file cấu hình môi trường:

```env
ELASTIC_URL=https://elastic.example.com
ELASTIC_USERNAME=elastic_user
ELASTIC_PASSWORD=elastic_pass
ELASTIC_INDEX=vanban_phapluat
ELASTIC_VERIFY_SSL=true
ELASTIC_TIMEOUT=60

# Nếu Tesseract không trong PATH
TESSERACT_CMD=/usr/local/bin/tesseract
# Poppler path nếu cần
POPPLER_PATH=/opt/homebrew/bin
```

3. Kiểm tra kết nối Elasticsearch (tuỳ chọn):

```bash
# ví dụ kiểm tra bằng curl
curl -u "{ELASTIC_USERNAME}:{ELASTIC_PASSWORD}" -k "{ELASTIC_URL}"
```

---

## 4) Chạy pipeline

- Chạy pipeline mặc định (số trang / số pdf có thể cấu hình bằng tham số):

```bash
python main.py
```

- Ví dụ: crawl 5 trang và xử lý 10 PDF

```bash
python main.py --pages 5 --pdfs 10
```

- Tùy chọn hữu ích:
  - `--no-details` : không fetch trang chi tiết (nhanh hơn nhưng có thể thiếu link PDF)
  - `--create-index` : tạo/reset index Elasticsearch theo mapping trong project
  - `--search "từ khóa"` : chạy tìm kiếm mẫu trên index

---

## 5) Mapping & cấu trúc index Elasticsearch (chi tiết)

Index mặc định: `vanban_phapluat` (hoặc `ELASTIC_INDEX` trong `.env`). Indexer khởi tạo mapping nhằm tối ưu cho tiếng Việt.

Các field chính:

- `title` (text + keyword)
- `number` (số văn bản)
- `type` (loại văn bản)
- `issuer` (cơ quan ban hành)
- `issue_date` (date)
- `summary` (short summary / text)
- `full_text` (toàn văn OCR, text)
- `pdf_url` (keyword)
- `url` (keyword)

Gợi ý mapping (ví dụ rút gọn):

```json
{
  "settings":{
    "analysis":{
      "analyzer":{
        "vietnamese_analyzer":{
          "tokenizer":"standard",
          "filter":["lowercase","asciifolding"]
        }
      }
    }
  },
  "mappings":{
    "properties":{
      "title":{"type":"text","analyzer":"vietnamese_analyzer"},
      "number":{"type":"keyword"},
      "issuer":{"type":"text","analyzer":"vietnamese_analyzer"},
      "issue_date":{"type":"date"},
      "summary":{"type":"text","analyzer":"vietnamese_analyzer"},
      "full_text":{"type":"text","analyzer":"vietnamese_analyzer"},
      "pdf_url":{"type":"keyword"},
      "url":{"type":"keyword"}
    }
  }
}
```

Lưu ý: project có thể bổ sung n-gram hoặc edge_ngram cho tính năng gợi ý/auto-complete. Nếu muốn tìm kiếm theo cụm, cân nhắc thêm `search_analyzer` và `highlight` trong truy vấn.

---

## 6) Cách hoạt động của Crawler (chi tiết kỹ thuật)

Luồng chính:

1. Gửi request tới trang tìm kiếm danh sách văn bản (mặc định `scraping.base_url` trong config).
2. Parse HTML để lấy các metadata sơ bộ (title, url chi tiết, số, ngày ban hành, tóm tắt).
3. Nếu bật `fetch details`, truy cập trang chi tiết để tìm phần "Tệp đính kèm" -> lấy URL PDF.
4. Ghi metadata vào `data/02_scraped/` (JSON), và ghi log.
5. Downloader sẽ lấy file PDF, lưu vào `data/03_pdfs/`.
6. OCR: convert PDF -> ảnh (poppler), gọi Tesseract với ngôn ngữ `vie`, lưu kết quả vào `data/04_ocr_cache/`.
7. Indexer gom metadata + full_text và index vào Elasticsearch theo batch.

---

## 7) Hướng dẫn phát triển / mở rộng

Các trường hợp thường gặp:

- Thêm trường metadata mới:
  1. Cập nhật crawler để thu field mới và lưu vào JSON scraped.
  2. Cập nhật model mapping trong `src/indexer/elasticsearch_indexer.py` để thêm property.
  3. Tái tạo index (`--create-index`) và reindex dữ liệu cũ nếu cần.

- Cải thiện OCR: tăng `ocr.dpi` (ví dụ 400).

- Thêm analyzer/filters cho tiếng Việt: mở `src/indexer/elasticsearch_indexer.py`, thêm cấu hình `analysis` (tokenizer/filter) rồi tạo index mới.

---

## 8) Khắc phục sự cố thường gặp

- Tesseract trả về lỗi / không tìm thấy: kiểm tra `TESSERACT_CMD`.
- OCR cho kết quả rác: tăng DPI.