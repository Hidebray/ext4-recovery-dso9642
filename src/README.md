# Đồ án giữa kỳ — Phục hồi dữ liệu trên Ext4 (Nhóm DSO9642)

## Thông tin nhóm & Phân công mã nguồn

- **Mã nhóm:** `DSO9642`
- **Hệ thống tập tin:** `ext4`
- **Phần cộng điểm đăng ký:** `--repair` (Tình huống 1, 2, 3 và `ext`) và tự làm hỏng / tự phục hồi **`ext-root`** (`mo_rong.json`)
- **Môi trường:** Python 3.9+, **chỉ sử dụng thư viện chuẩn** (`struct`, không dùng thư viện phân tích FS hay gọi lệnh ngoài).

| MSSV | Họ và tên | Tệp / Mô-đun phụ trách | Công việc chính |
| :---: | :--- | :--- | :--- |
| `23120256` | **Trần Đại Hiệp** | `ext4_core.py`, `ext4_helpers.py`, `phuc_hoi/case1.py`, `phuc_hoi/case2.py`, `bai_lam.py` (`info`, `case1`, `case2`) | Giải mã cấu trúc byte Ext4 (`Superblock`, `GDT`, `Inode`, `Extent Tree`, `Directory Entry`, đọc dữ liệu file); lệnh `--info`; kiểm toán & khôi phục Tình huống 1; ghép Inode mồ côi Tình huống 2; viết báo cáo. |
| `23120253` | **Nguyễn Mạnh Hiền** | `jpeg_decoder.py`, `phuc_hoi/case3.py`, `phuc_hoi/case_ext.py`, `mo_rong.json`, `bai_lam.py` (`case3`, `case_ext`, `repair`, `corrupt`) | Bộ phân tích header & giải mã Huffman Baseline JPEG thuần Python; ghép mảnh Tình huống 3; chức năng sửa ảnh trên bản sao (`--repair` cho Case 1, 2, 3, `ext`); thiết kế & phục hồi tình huống mở rộng `ext-root` (`--corrupt`, `--case ext`); viết báo cáo. |

## Cấu trúc mã nguồn

| Tệp | Nội dung | Trạng thái |
| :--- | :--- | :--- |
| `bai_lam.py` | Lớp `BaiLam` nối các điểm vào `info`, `case1`, `case2`, `case3`, `case_ext`, `repair`, `corrupt` | Nhóm viết |
| `ext4_core.py` | 6 hàm đọc lõi Ext4 (`read_superblock`, `read_gdt`, `read_inode`, `read_extents`, `read_dir_entries`, `read_file_data`) | Nhóm thêm |
| `ext4_helpers.py` | Tiện ích điều hướng (`parse_basic_params`, `inode_offset`, `walk_files`, `detect_file_format`, `get_journal_blocks`) | Nhóm thêm |
| `jpeg_decoder.py` | Parser header & bộ giải mã Huffman Baseline JPEG thuần Python (`parse_jpeg_header`, `validate_jpeg`) | Nhóm thêm |
| `phuc_hoi/case1.py` | Kiểm toán Superblock, phục hồi & sửa ảnh Tình huống 1 (`check_superblock`, `recover_case1`, `repair_case1`) | Nhóm thêm |
| `phuc_hoi/case2.py` | Tìm & ghép Inode mồ côi, phục hồi & sửa ảnh Tình huống 2 (`match_orphan_inodes`, `recover_case2`, `repair_case2`) | Nhóm thêm |
| `phuc_hoi/case3.py` | Ghép 2 mảnh JPEG, phục hồi & sửa ảnh Tình huống 3 (`reassemble_jpeg_fragments`, `recover_case3`, `repair_case3`) | Nhóm thêm |
| `phuc_hoi/case_ext.py` | Phá, phục hồi & sửa ảnh mở rộng `ext-root` (`find_root_dir_block`, `recover_ext_root`, `repair_ext_root`, `corrupt_ext_root`) | Nhóm thêm |
| `nhom.json`, `mo_rong.json` | Khai báo nhóm và đặc tả tình huống mở rộng `ext-root` | Nhóm điền |
| `recover.py`, `binio.py`, `tienich.py`, `selftest.py` | Khung chương trình giảng viên cấp | Giữ nguyên |

## Hướng dẫn chạy

```bash
# Tự kiểm tra trên bộ ảnh mẫu
python selftest.py --mau ..\workdir\mau\ext4

# Đọc thông tin ảnh nguyên vẹn
python recover.py --image anh.img --info
python recover.py --image anh.img --info --json

# Phục hồi các tình huống 1, 2, 3 (kèm lưu nhật ký)
python recover.py --image case1.img --case 1 --out recovered/case1 --log logs/case1.jsonl
python recover.py --image case2.img --case 2 --out recovered/case2 --log logs/case2.jsonl
python recover.py --image case3.img --case 3 --out recovered/case3 --log logs/case3.jsonl

# Sửa ảnh trên bản sao (--repair cho tình huống 1, 2, 3 hoặc ext)
python recover.py --image case1.img --case 1 --out recovered/case1 --repair case1_repaired.img

# Phần cộng điểm: tự làm hỏng (ext-root) và tự phục hồi
python recover.py --image clean.img --corrupt mo_rong.json --out ext_root.img
python recover.py --image ext_root.img --case ext --out recovered/ext_root --log logs/ext_root.jsonl
```
