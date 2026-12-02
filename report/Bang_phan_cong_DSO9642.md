# BẢNG PHÂN CÔNG CÔNG VIỆC — ĐỒ ÁN GIỮA KỲ

- **Môn học:** An toàn và phục hồi dữ liệu
- **Mã nhóm:** `DSO9642`
- **Hệ thống tập tin:** Ext4

| STT | MSSV | Họ và tên | Mô-đun / Tệp mã nguồn phụ trách | Công việc cụ thể | Tỉ lệ đóng góp | Đánh giá hoàn thành |
| :---: | :---: | :--- | :--- | :--- | :---: | :---: |
| 1 | `23120256` | **Trần Đại Hiệp** | `ext4_core.py`<br>`ext4_helpers.py`<br>`phuc_hoi/case1.py`<br>`phuc_hoi/case2.py`<br>`bai_lam.py` (`info`, `case1`, `case2`) | - Phân tích byte cấu trúc Ext4 (Superblock, GDT, Bitmap, Inode, Extent Tree, Directory Entry).<br>- Xây dựng lõi đọc Ext4 và lệnh `--info`.<br>- Cài đặt kiểm toán Superblock & phục hồi Tình huống 1.<br>- Cài đặt tìm/ghép Inode mồ côi Tình huống 2.<br>- Viết Báo cáo kỹ thuật (Chương 1, 2, 3). | 50% | 100% |
| 2 | `23120253` | **Nguyễn Mạnh Hiền** | `jpeg_decoder.py`<br>`phuc_hoi/case3.py`<br>`phuc_hoi/case_ext.py`<br>`mo_rong.json`<br>`bai_lam.py` (`case3`, `case_ext`, `repair`, `corrupt`) | - Xây dựng bộ giải mã Baseline JPEG (parser header + giải mã Huffman MCU) thuần Python.<br>- Cài đặt thuật toán ghép mảnh Tình huống 3.<br>- Cài đặt phần cộng điểm: `--repair` (Case 1, 2, 3, `ext`) và tình huống mở rộng `ext-root` (`--corrupt`, `--case ext`).<br>- Kiểm thử `selftest.py`, đối chiếu nhật ký & viết Báo cáo kỹ thuật (Chương 4, 5, Phụ lục). | 50% | 100% |
