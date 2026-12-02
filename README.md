# Đồ án Giữa kỳ — Phục hồi Dữ liệu trên Ext4 (Nhóm `DSO9642`)

## Cấu trúc Thư mục Dự án

```text
Mid_term/
├── README.md                  # Mục lục & hướng dẫn chạy nhanh
├── docs/                      # Tài liệu phân tích, sơ đồ & kế hoạch
│   ├── note.md                # Ghi chú bóc tách từng byte Ext4 (clean.img -> Chương 1 báo cáo)
│   ├── ext4_explorer.html     # Giao diện tương tác 7 bước đọc Ext4 (mở trực tiếp bằng Chrome/Edge)
├── src/                       # Mã nguồn chính (Python 3.9+ stdlib — dùng để chấm & nộp)
│   ├── recover.py             # CLI khung (không sửa)
│   ├── binio.py               # Đọc/ghi byte khung (không sửa)
│   ├── tienich.py             # Nhật ký & lưu kết quả khung (không sửa)
│   ├── selftest.py            # Tự kiểm tra trên bộ mẫu (không sửa)
│   ├── ext4_core.py           # Các hàm đọc cấu trúc Ext4 thuần túy theo slide
│   ├── bai_lam.py             # Cài đặt info, case1, case2, case3, case_ext, repair, corrupt
│   └── nhom.json              # Thông tin nhóm DSO9642 & khai báo phần cộng điểm
├── output/                    # Đầu ra chương trình (tách riêng khỏi src/)
│   ├── recovered/             # Các tập tin phục hồi + SHA256SUMS (case1, case2, case3, ext)
│   └── logs/                  # Nhật ký JSONL chạy trên ảnh nhóm DSO9642
├── report/                    # Nơi lưu Báo cáo PDF (<= 20 trang) & Bảng phân công
├── workdir/                   # Ảnh .img đã giải nén để test (KHÔNG đính kèm khi nộp)
│   ├── mau/ext4/              # Ảnh mẫu công khai (clean, case1, case2, case3)
│   └── nhom/DSO9642/ext4/     # Ảnh đề thật của nhóm DSO9642 (case1, case2, case3)
├── data/                      # Gói dữ liệu & khung mã gốc của giảng viên (giữ nguyên)
├── requirement/               # Đề bài PDF & quy cách nộp bài Submission.md
└── slide/                     # Bài giảng Cấu trúc hệ thống tập tin Ext4.pdf
```

## Lệnh Chạy & Kiểm thử Nhanh

```powershell
cd d:\Project\Recovery\Mid_term\src

# Kiểm thử tự động trên bộ ảnh mẫu
python selftest.py --mau ..\workdir\mau\ext4

# Xem thông số & cây tập tin trên ảnh sạch
python recover.py --image ..\workdir\mau\ext4\clean.img --info
python recover.py --image ..\workdir\mau\ext4\clean.img --info --json

# Chạy phục hồi trên ảnh nhóm DSO9642 (khi hoàn thành từng case)
python recover.py --image ..\workdir\nhom\DSO9642\ext4\case1.img --case 1 --out ..\output\recovered\case1 --log ..\output\logs\case1.jsonl
python recover.py --image ..\workdir\nhom\DSO9642\ext4\case2.img --case 2 --out ..\output\recovered\case2 --log ..\output\logs\case2.jsonl
python recover.py --image ..\workdir\nhom\DSO9642\ext4\case3.img --case 3 --out ..\output\recovered\case3 --log ..\output\logs\case3.jsonl
```
