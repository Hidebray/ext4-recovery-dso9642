## 1. Boot Padding (Vùng đệm Boot — 1 024 B)
* **Offset:** `0x000` – `0x3FF` (1 024₁₀ = `0x400`₁₆; đánh chỉ số từ `0x000` nên byte cuối là `0x3FF`)
* **Vị trí:** Chiếm 1 024 B đầu tiên trong **Block 0** (`0x000` – `0xFFF`, kích thước 4 096 B) của Group 0.
* **Đặc điểm:** Chứa toàn byte `0x00`; không có BPB hay chữ ký `55 AA` tại `0x1FE` (khác FAT32/NTFS).
* **Ý nghĩa:**
  * Chừa sẵn 2 sector đầu cho trình nạp khởi động (bootloader như GRUB/LILO) tránh ghi đè siêu dữ liệu Ext4.
  * Giữ cho **Superblock luôn bắt đầu cố định tại `0x400`** bất kể kích thước block (với block 4 KiB thì Superblock nằm chung Block 0 nên `s_first_data_block = 0`).

## 2. Superblock (1 024 B)
* **Offset:** `0x400` – `0x7FF` (nằm trong Block 0 ngay sau 1 024 B Boot Padding; đoạn dư `0x800` – `0xFFF` dài 2 048 B là padding trống `0x00`).
* **Quy ước byte:** **Little-Endian** (byte thấp đứng trước, đọc ngược từng byte từ phải sang trái).

### 2.1. Nửa đầu Superblock — Tham số hình học đĩa (`0x400` – `0x43B`)

| Offset tuyệt đối | Offset trong SB | Trường | Size | Raw Hex (HxD) | Giá trị (LE) | Ý nghĩa / Suy luận |
| :---: | :---: | :--- | :---: | :---: | :---: | :--- |
| `0x400` | `+0x00` | `s_inodes_count` | 4 B | `00 80 00 00` | `0x00008000` = **32 768** | Tổng số inode của volume |
| `0x404` | `+0x04` | `s_blocks_count_lo` | 4 B | `00 00 02 00` | `0x00020000` = **131 072** | Tổng số block (32 bit thấp) |
| `0x408` | `+0x08` | `s_r_blocks_count_lo` | 4 B | `99 19 00 00` | `0x00001999` = **6 553** | Số block dự trữ cho root (~5%) |
| `0x40C` | `+0x0C` | `s_free_blocks_count_lo` | 4 B | `2F E6 01 00` | `0x0001E62F` = **124 463** | Số block còn trống |
| `0x410` | `+0x10` | `s_free_inodes_count` | 4 B | `EF 7F 00 00` | `0x00007FEF` = **32 751** | Số inode còn trống (`32 768 − 32 751 = 17` inode đang dùng) |
| `0x414` | `+0x14` | `s_first_data_block` | 4 B | `00 00 00 00` | **0** | Block đầu tiên = `0` (vì `block_size ≥ 2 048 B`) |
| `0x418` | `+0x18` | `s_log_block_size` | 4 B | `02 00 00 00` | **2** | `block_size = 1 024 × 2² = 4 096 B` (**Case 1 phá**) |
| `0x420` | `+0x20` | `s_blocks_per_group` | 4 B | `00 80 00 00` | `0x00008000` = **32 768** | Số block/nhóm ⇒ `⌈131 072 / 32 768⌉ = 4` nhóm (**Case 1 phá**) |
| `0x428` | `+0x28` | `s_inodes_per_group` | 4 B | `00 20 00 00` | `0x00002000` = **8 192** | Số inode/nhóm (**Case 1 phá**) |
| `0x438` | `+0x38` | `s_magic` | 2 B | `53 EF` | **`0xEF53`** | Chữ ký nhận dạng Ext2/3/4 |

* **Kiểm chứng chéo (cơ sở lý thuyết cho Case 1):**
  * Dung lượng ảnh = `s_blocks_count × block_size` = `131 072 × 4 096` = `536 870 912 B` = **512 MiB** ✓
  * Tổng inode = `group_count × s_inodes_per_group` = `4 × 8 192` = **32 768** = `s_inodes_count` ✓

### 2.2. Nửa sau Superblock — Kích thước bản ghi & Cờ tính năng (`0x44C` – `0x553`)

| Offset tuyệt đối | Offset trong SB | Trường | Size | Raw Hex (HxD) | Giá trị (LE) | Ý nghĩa / Suy luận |
| :---: | :---: | :--- | :---: | :---: | :---: | :--- |
| `0x44C` | `+0x4C` | `s_rev_level` | 4 B | `01 00 00 00` | **1** | Phiên bản động (`DYNAMIC_REV`) — cho phép `s_inode_size` > 128 B |
| `0x454` | `+0x54` | `s_first_ino` | 4 B | `0B 00 00 00` | **11** | Inode không dành riêng đầu tiên (thường là `lost+found`; 1–10 dành riêng) |
| `0x458` | `+0x58` | `s_inode_size` | 2 B | `00 01` | `0x0100` = **256 B** | Kích thước 1 Inode (256 B thay vì 128 B cổ điển) |
| `0x45C` | `+0x5C` | `s_feature_compat` | 4 B | `3C 00 00 00` | **`0x3C`** | `0x04` `has_journal` \| `0x08` `ext_attr` \| `0x10` `resize_inode` \| `0x20` `dir_index` |
| `0x460` | `+0x60` | `s_feature_incompat` | 4 B | `C2 02 00 00` | **`0x2C2`** | `0x002` `filetype` \| `0x040` `extents` \| `0x080` `64bit` \| `0x200` `flex_bg` |
| `0x464` | `+0x64` | `s_feature_ro_compat` | 4 B | `6B 00 00 00` | **`0x6B`** | `0x001` `sparse_super` \| `0x002` `large_file` \| `0x008` `huge_file` \| `0x020` `dir_nlink` \| `0x040` `extra_isize` (**tắt `0x400 metadata_csum`**) |
| `0x468` | `+0x68` | `s_uuid` | 16 B | `28 A7 E4 30 ... C9 7E` | UUID volume | Định danh duy nhất — dùng khớp **Backup Superblock** ở Case 1 |
| `0x478` | `+0x78` | `s_volume_name` | 16 B | `4C 41 42 5F 45 58 54 34` | `"LAB_EXT4"` | Nhãn phân vùng (ASCII) |
| `0x4E0` | `+0xE0` | `s_journal_inum` | 4 B | `08 00 00 00` | **8** | Inode chứa Journal (JBD2) |
| `0x4FE` | `+0xFE` | `s_desc_size` | 2 B | `40 00` | `0x0040` = **64 B** | Kích thước 1 Group Descriptor (có hiệu lực vì cờ `64bit` đang bật) |
| `0x550` | `+0x150` | `s_blocks_count_hi` | 4 B | `00 00 00 00` | **0** | 32 bit cao của tổng số block (ảnh 512 MiB < 16 TiB nên = 0) |

* **Ý nghĩa 4 cờ quyết định toàn bộ cách đọc các vùng phía sau (Slide 14):**
  * `filetype` (`0x002`): mỗi Directory Entry có byte `file_type` tại `+0x07` (`1`=file, `2`=dir).
  * `extents` (`0x040`): 60 byte `i_block` trong Inode là **Extent Tree** (magic `0xF30A`), không phải 15 con trỏ Ext2/3.
  * `64bit` (`0x080`): mỗi Group Descriptor dài **64 B** (`s_desc_size = 64`), có thêm phần `_hi` tại `+0x20/+0x24/+0x28`.
  * `flex_bg` (`0x200`): bitmap và bảng inode của cả 4 nhóm được gom nằm chung trong Group 0 → **bắt buộc đọc địa chỉ từ GDT, không được đoán theo công thức nhóm**.
  * `sparse_super` (`0x001`): Backup Superblock chỉ tồn tại ở nhóm `0, 1` và lũy thừa của `3, 5, 7` → với 4 nhóm (`0..3`) thì chỉ có ở **Group 1** và **Group 3**.
  * **Tắt `metadata_csum` (`0x400`):** `0x6B` không có bit `0x400` (khác Slide 14 là `0x46B`), khớp lệnh đề bài `mkfs.ext4 -O ^metadata_csum` → không phải tính lại CRC32C khi làm `--repair` / `--corrupt`.

## 3. Group Descriptor Table (GDT) & Bitmap (Block 1: `0x1000`)

### 3.1. Vị trí & Cấu trúc GDT (Slide 17–19)
* **Vị trí bắt đầu:** Nằm ở block ngay sau block chứa Superblock:
  * `GDT_offset = (s_first_data_block + 1) × block_size = (0 + 1) × 0x1000 = 0x1000` (Block 1).
* **Kích thước mỗi descriptor:** Vì cờ `64bit` bật → `desc_size = s_desc_size = 64 B` (`0x40`).
* **Địa chỉ descriptor nhóm `g`:** `desc(g) = 0x1000 + g × 0x40` (có 4 nhóm `g = 0..3` → chiếm `0x1000` – `0x10FF`, tổng 256 B).
* **Quy tắc tính offset từ số block (Slide 7):** Với `block_size = 4 096 = 0x1000`, chỉ cần **nhân số block (hệ hex) với `0x1000` (thêm 3 chữ số `0` vào cuối)**.

| Group | Offset GDT | `bg_block_bitmap_lo` (`+0x00`, 4 B) | `bg_inode_bitmap_lo` (`+0x04`, 4 B) | `bg_inode_table_lo` (`+0x08`, 4 B) | `free_blk` (`+0x0C`, 2 B) | `free_ino` (`+0x0E`, 2 B) | `used_dirs` (`+0x10`, 2 B) | `flags` (`+0x12`, 2 B) |
| :---: | :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| **BG 0** | `0x1000` | `41 00 00 00` → blk **65** (`0x41000`) | `45 00 00 00` → blk **69** (`0x45000`) | `49 00 00 00` → blk **73** (`0x49000`) | `B1 76` = **30 385** | `EF 1F` = **8 175** | `03 00` = **3** | `04 00` (`0x04`) |
| **BG 1** | `0x1040` | `42 00 00 00` → blk **66** (`0x42000`) | `46 00 00 00` → blk **70** (`0x46000`) | `49 02 00 00` → blk **585** (`0x249000`) | `BF 7F` = **32 703** | `00 20` = **8 192** | `00 00` = **0** | `04 00` (`0x04`) |
| **BG 2** | `0x1080` | `43 00 00 00` → blk **67** (`0x43000`) | `47 00 00 00` → blk **71** (`0x47000`) | `49 04 00 00` → blk **1 097** (`0x449000`) | `00 70` = **28 672** | `00 20` = **8 192** | `00 00` = **0** | `04 00` (`0x04`) |
| **BG 3** | `0x10C0` | `44 00 00 00` → blk **68** (`0x44000`) | `48 00 00 00` → blk **72** (`0x48000`) | `49 06 00 00` → blk **1 609** (`0x649000`) | `BF 7F` = **32 703** | `00 20` = **8 192** | `00 00` = **0** | `04 00` (`0x04`) |

*(Lưu ý: các phần 32 bit cao `_hi` tại `+0x20`, `+0x24`, `+0x28` đều là `00 00 00 00` vì ảnh < 16 TiB; cờ `0x04` = `EXT4_BG_INODE_ZEROED` nghĩa là bảng inode đã được khởi tạo về 0.)*

* **Ý nghĩa của GDT:**
  * Đóng vai trò **bảng mục lục / chỉ đường cho từng Block Group**: lưu tọa độ chính xác của `Block Bitmap`, `Inode Bitmap`, `Inode Table` và thống kê số block trống, inode trống, số thư mục của mỗi nhóm.
  * Vì Ext4 bật `flex_bg` (gom siêu dữ liệu của nhiều nhóm nằm chung một chỗ), muốn tìm Bảng Inode hay Bitmap của bất kỳ nhóm nào đều **bắt buộc tra địa chỉ từ GDT**, không thể đoán cố định theo vị trí đầu nhóm.

### 3.2. Inode Bitmap của Group 0 (Block 69: `0x45000`, Slide 20)
* **Ý nghĩa của Inode Bitmap:**
  * Là **bảng điểm danh dạng bit** quản lý trạng thái cấp phát của toàn bộ inode trong một Block Group (`1` = inode đã được cấp phát/đang sử dụng, `0` = inode trống).
  * Trong phục hồi dữ liệu (**Tình huống 2**), đối chiếu `Inode Bitmap` với các inode đang được thư mục tham chiếu giúp phát hiện ngay các **inode "mồ côi"** (bit = `1` nhưng mất tên trong thư mục `DATA`).
* **Quy tắc đọc bit:** Đọc **từ bit thấp nhất (bit 0 — ngoài cùng bên phải) sang trái**.
  * Inode `n` (đánh số từ 1) → vị trí `k = (n − 1) mod s_inodes_per_group` → nằm tại byte `k >> 3`, bit `k & 7`.
* **Raw Hex tại `0x45000`:** `FF FF 01 00 00 00 ...`
  * **Byte 0 (`0xFF` = `1111 1111`):** bit 0..7 đều = `1` → **Inode 1 – 8** đang dùng.
  * **Byte 1 (`0xFF` = `1111 1111`):** bit 0..7 đều = `1` → **Inode 9 – 16** đang dùng.
  * **Byte 2 (`0x01` = `0000 0001`):** chỉ **bit 0 = `1`** → **Inode 17** đang dùng; bit 1..7 = `0` → Inode 18 trở đi trống.
* **Đối chiếu chéo:** Tổng cộng **17 inode đang dùng** (`1..17`) ⇒ `8 192 − 17 = 8 175`, khớp đúng `BG0.free_ino = 8 175` và `Superblock.s_free_inodes_count = 32 751`.

## 4. Inode 2 (Thư mục gốc `/`) & Cây Extent (`0x49100`, Slide 21–31)

* **Ý nghĩa của Inode & Cây Extent:**
  * **Inode (256 B):** Là "hồ sơ lý lịch" của mỗi tập tin hoặc thư mục (lưu loại file, kích thước, thời gian, trạng thái xóa và vị trí dữ liệu). **Inode không chứa tên tập tin.**
  * Inode đánh số từ **1** (1–10 dành riêng; **Inode 2 luôn là thư mục gốc `/`**; Inode 11 là `lost+found`; từ 12 trở đi là dữ liệu người dùng).
  * **Cây Extent (`i_block`, 60 B tại `+0x28`):** Là bản đồ ánh xạ dữ liệu của Ext4 — gồm 1 **Header (12 B, magic `0xF30A`)** và tối đa **4 mục Extent (12 B/mục)**, mỗi mục mô tả một dải block liên tiếp `(block logic đầu, độ dài, block vật lý đầu)`.

### 4.1. Công thức định vị Inode số `n` bất kỳ (Slide 23)
```text
g      = (n − 1) div s_inodes_per_group
i      = (n − 1) mod s_inodes_per_group
offset = inode_table(g) × block_size + i × s_inode_size
```
* **Áp dụng cho Inode 2 (Thư mục gốc `/`):**
  * `g = (2 − 1) div 8 192 = 0` → tra GDT nhóm 0: `inode_table(0) = block 73` (`0x49000`).
  * `i = (2 − 1) mod 8 192 = 1`.
  * `offset = 0x49000 + 1 × 0x100 = 0x49100` *(mỗi Inode dài `256 B = 0x100`)*.

### 4.2. Giải mã Inode 2 (`0x49100` – `0x491FF`, đủ 256 B)
* **Phạm vi đầy đủ trên đĩa:** `0x49100` – `0x491FF` (`256 B = 0x100`).
* **Các trường thực sự dùng (nằm trong 64 B đầu `0x49100` – `0x4913F`):**

| Offset tuyệt đối | Offset trong Inode | Trường | Size | Raw Hex (HxD) | Giá trị (LE) | Ý nghĩa |
| :---: | :---: | :--- | :---: | :---: | :---: | :--- |
| `0x49100` | `+0x00` | `i_mode` | 2 B | `ED 41` | **`0x41ED`** | 4 bit cao `0x4` = **Thư mục**, quyền `0755` (`rwxr-xr-x`) |
| `0x49104` | `+0x04` | `i_size_lo` | 4 B | `00 10 00 00` | **4 096 B** | Kích thước thư mục gốc (đúng 1 block) |
| `0x49114` | `+0x14` | `i_dtime` | 4 B | `00 00 00 00` | **0** | Thời điểm xóa = 0 → Inode đang tồn tại |
| `0x4911A` | `+0x1A` | `i_links_count` | 2 B | `04 00` | **4** | Số hard link (`.`, `..`, và `..` của `lost+found`, `DATA`) |
| `0x4911C` | `+0x1C` | `i_blocks_lo` | 4 B | `08 00 00 00` | **8** | Số **sector 512 B** đã cấp (`8 × 512 = 4 096 B`) |
| `0x49120` | `+0x20` | `i_flags` | 4 B | `00 00 08 00` | **`0x00080000`** | Cờ `EXTENTS` bật → 60 B tại `+0x28` là **Cây Extent** |
| `0x49128` | `+0x28` | `eh_magic` | 2 B | `0A F3` | **`0xF30A`** | Chữ ký nhận diện Extent Header ✓ |
| `0x4912A` | `+0x2A` | `eh_entries` | 2 B | `01 00` | **1** | Số mục extent hiện có (tối đa `eh_max = 4` tại `+0x2C`) |
| `0x4912E` | `+0x2E` | `eh_depth` | 2 B | `00 00` | **0** | Độ sâu `0` → các mục kế tiếp là **nút lá (leaf)** trỏ thẳng dữ liệu |
| `0x49134` | `+0x34` | `ee_block` | 4 B | `00 00 00 00` | **0** | Bắt đầu từ block logic 0 của thư mục `/` |
| `0x49138` | `+0x38` | `ee_len` | 2 B | `01 00` | **1** | Độ dài dải dữ liệu = **1 block** |
| `0x4913A` | `+0x3A` | `ee_start_hi` | 2 B | `00 00` | **0** | 16 bit cao của số block vật lý |
| `0x4913C` | `+0x3C` | `ee_start_lo` | 4 B | `49 08 00 00` | `0x0849` = **2 121** | Block vật lý bắt đầu của thư mục gốc `/` |

* **Kết luận đường dẫn nhảy tiếp:**
  * Dữ liệu của thư mục gốc `/` nằm tại **Block `0x849` (2 121)** ⇒ Offset trong HxD = `0x849 × 0x1000` = **`0x849000`** (dài 4 096 B: `0x849000` – `0x849FFF`).

## 5. Khối Thư mục gốc `/` (`0x849000` – `0x849FFF`, Block 2 121 — 4 096 B, Slide 34–37)

* **Ý nghĩa của Directory Block:** Vì Inode không lưu tên tập tin, nội dung của 1 thư mục là danh sách các bản ghi **`ext4_dir_entry_2`** nối tiếp nhau để **ánh xạ Tên ↔ Số Inode**.

### 5.1. Cấu trúc chuẩn của 1 Entry (`ext4_dir_entry_2`, Slide 35)

| Offset trong Entry | Trường | Size | Kiểu | Ý nghĩa |
| :---: | :--- | :---: | :---: | :--- |
| `+0x00` | `inode` | 4 B | `uint32` (LE) | Số Inode mà tên trỏ tới (`0` = entry trống / **bị phá ở Case 2**) |
| `+0x04` | `rec_len` | 2 B | `uint16` (LE) | Tổng chiều dài entry = bước nhảy sang entry kế tiếp (bội của 4) |
| `+0x06` | `name_len` | 1 B | `uint8` | Độ dài thật của tên (tính bằng byte) |
| `+0x07` | `file_type` | 1 B | `uint8` | Loại: `1` = tập tin thường, `2` = thư mục |
| `+0x08` | `name` | `name_len` B | ASCII | Tên (không có `\0`; đọc đúng `name_len` byte ở cột Hex, rồi đệm `00` tròn bội 4) |

* **Quy tắc duyệt (Slide 37):** Luôn nhảy sang entry sau bằng **`pos = pos + rec_len`** (KHÔNG cộng `name_len`). Entry cuối cùng kéo dài `rec_len` tới hết block (`4 096 B`).

### 5.2. Giải mã 4 entry trong thư mục gốc `/` (`0x849000` – `0x849FFF`)

| Offset tuyệt đối | `inode` (`+0x00`, 4 B) | `rec_len` (`+0x04`, 2 B) | `name_len` (`+0x06`) | `file_type` (`+0x07`) | Tên (`+0x08`, Hex → ASCII) |
| :---: | :---: | :---: | :---: | :---: | :--- |
| `0x849000` | `02 00 00 00` → **2** | `0C 00` → **12** | `01` (1) | `02` (thư mục) | `2E` → **`.`** (chính `/`) |
| `0x84900C` | `02 00 00 00` → **2** | `0C 00` → **12** | `02` (2) | `02` (thư mục) | `2E 2E` → **`..`** (cha của `/` vẫn là `/`) |
| `0x849018` | `0B 00 00 00` → **11** | `14 00` → **20** | `0A` (10) | `02` (thư mục) | `6C 6F ... 64` → **`lost+found`** |
| `0x84902C` | `0C 00 00 00` → **12** | `D4 0F` → **4 052** | `04` (4) | `02` (thư mục) | `44 41 54 41` → **`DATA`** *(entry cuối: `44 + 4 052 = 4 096`)* |

*(Mẹo cộng điểm `ext-root`: chỉ duy nhất block thư mục gốc `/` có cả `.` lẫn `..` cùng bằng `inode = 2`!)*

---

## 6. Thư mục `DATA` (Inode 12 → Block 2 127) & Cây thư mục tổng quát (Slide 39–40)

### 6.1. Định vị & giải mã Inode 12 (`0x49B00` – `0x49BFF`, đủ 256 B)
* **Tính vị trí:** `g = (12 − 1) // 8 192 = 0`, `i = 11` (`0xB`) ⇒ `offset = 0x49000 + 11 × 0x100` = **`0x49B00`**.

| Offset tuyệt đối | Offset trong Inode | Trường | Raw Hex (HxD) | Giá trị (LE) | Ý nghĩa |
| :---: | :---: | :--- | :---: | :---: | :--- |
| `0x49B00` | `+0x00` | `i_mode` | `ED 41` | **`0x41ED`** | Thư mục (`0x4xxx`), quyền `0755` |
| `0x49B04` | `+0x04` | `i_size_lo` | `00 10 00 00` | **4 096 B** | Kích thước thư mục `DATA` (đúng 1 block) |
| `0x49B1A` | `+0x1A` | `i_links_count` | `02 00` | **2** | `.` và entry `DATA` ở `/` (không có thư mục con) |
| `0x49B20` | `+0x20` | `i_flags` | `00 00 08 00` | **`0x00080000`** | Dùng Cây Extent |
| `0x49B28` | `+0x28` | `eh_magic` / `eh_entries` / `eh_depth` | `0A F3` / `01 00` / `00 00` | `0xF30A` / **1** / **0** | 1 extent lá |
| `0x49B38` | `+0x38` | `ee_len` | `01 00` | **1** | Dài 1 block |
| `0x49B3C` | `+0x3C` | `ee_start_lo` | `4F 08 00 00` | `0x084F` = **2 127** | Block vật lý bắt đầu của thư mục `DATA` |

* **Cách tính ra offset `0x84F000` (từ `ee_start` của Inode 12):**
  1. Đọc 4 byte `ee_start_lo` tại `0x49B3C`: raw `4F 08 00 00` → đảo Little-Endian thành **`0x0000084F`** (`8×256 + 4×16 + 15 = 2 127`, ghép với `ee_start_hi = 0` tại `+0x3A`).
  2. Áp dụng công thức đổi số block sang byte offset: `offset = số_block × block_size` (`block_size = 4 096 = 0x1000`):
     * **Thập phân:** `2 127 × 4 096` = **`8 712 192`** byte.
     * **Hệ Hex:** `0x84F × 0x1000` = **`0x84F000`** *(thêm 3 chữ số `0` vào cuối `0x84F`)*.
  3. Vì `ee_len = 1` (dài 1 block = `4 096 B` = `0x1000`), khối thư mục `DATA` chiếm trọn phạm vi **`0x84F000` – `0x84FFFF`**.

### 6.2. Giải mã khối thư mục `DATA` (`0x84F000` – `0x84FFFF`, Block 2 127 — 4 096 B)

| Offset tuyệt đối | `inode` (`+0x00`, 4 B) | `rec_len` (`+0x04`, 2 B) | `name_len` (`+0x06`) | `file_type` (`+0x07`) | Tên (`+0x08`, ASCII) |
| :---: | :---: | :---: | :---: | :---: | :--- |
| `0x84F000` | `0C 00 00 00` → **12** | `0C 00` → **12** | `01` (1) | `02` (thư mục) | `.` (chính `DATA`) |
| `0x84F00C` | `02 00 00 00` → **2** | `0C 00` → **12** | `02` (2) | `02` (thư mục) | `..` (cha của `DATA` là `/`) |
| `0x84F018` | `0D 00 00 00` → **13** | `10 00` → **16** | `07` (7) | `01` (tập tin) | **`F41.TXT`** |
| `0x84F028` | `0E 00 00 00` → **14** | `10 00` → **16** | `07` (7) | `01` (tập tin) | **`K03.PNG`** |
| `0x84F038` | `0F 00 00 00` → **15** | `10 00` → **16** | `07` (7) | `01` (tập tin) | **`W04.JPG`** |
| `0x84F048` | `10 00 00 00` → **16** | `10 00` → **16** | `07` (7) | `01` (tập tin) | **`X24.PDF`** |
| `0x84F058` | `11 00 00 00` → **17** | `A8 0F` → **4 008** | `07` (7) | `01` (tập tin) | **`D79.JPG`** *(entry cuối: `88 + 4 008 = 4 096`)* |

### 6.3. Cây thư mục tổng quát của `clean.img`
```text
/  (Inode 2 → block 2 121 @ 0x849000)
├── lost+found/  (Inode 11)
└── DATA/        (Inode 12 → block 2 127 @ 0x84F000)
    ├── F41.TXT  (Inode 13)
    ├── K03.PNG  (Inode 14)
    ├── W04.JPG  (Inode 15)
    ├── X24.PDF  (Inode 16)
    └── D79.JPG  (Inode 17)
```

---

## 7. Truy xuất Dữ liệu 5 Tập tin (`Inode 13 – 17` → Data Blocks, Slide 41 & 49)

* **Ý nghĩa & Công thức cắt dữ liệu (bỏ Slack Space):**
  * Từ mỗi Inode tập tin (`i_mode = 0x81A4`: tập tin thường `0x8xxx`, quyền `0644`), ta đọc **`i_size`** (`+0x04`, kích thước thật theo byte) và **Extent** (`ee_len` tại `+0x38`, `ee_start_lo` tại `+0x3C`).
  * **Byte bắt đầu:** `start = ee_start × block_size` (`ee_start × 0x1000`).
  * **Byte kết thúc thật:** `end = start + i_size − 1` *(trừ 1 vì tính cả byte tại `start`)*.
  * **Slack Space:** Phần thừa ở cuối block cuối (`end + 1` → hết block đã cấp, toàn `0x00`) **phải cắt bỏ** để SHA-256 khớp tuyệt đối bản gốc.

### 7.1. Tổng hợp Inode & Vùng dữ liệu của cả 5 tập tin trong `DATA/`

| Tập tin | Inode & Phạm vi (256 B) | `i_size` (`+0x04`) | Extent (`ee_len`, `ee_start`) | Vùng dữ liệu thật (`start` – `end`) | Slack | Header (`start`) → Footer (`end`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **`F41.TXT`** | **13** (`0x49C00`–`0x49CFF`) | `B9 00 00 00` = **185 B** | `1` blk, blk `2 128` (`0x850`) | `0x850000` – `0x8500B8` | 3 911 B | `"Ghi chu:..."` → `...A7792D9\n` (ASCII) |
| **`K03.PNG`** | **14** (`0x49D00`–`0x49DFF`) | `3C C7 03 00` = **247 612 B** | `61` blk, blk `2 129` (`0x851`) | `0x851000` – `0x88D73B` | 2 244 B | `89 50 4E 47 0D 0A 1A 0A` → `49 45 4E 44 AE 42 60 82` (`IEND`) |
| **`W04.JPG`** | **15** (`0x49E00`–`0x49EFF`) | `C0 1B 03 00` = **203 712 B** | `50` blk, blk `2 190` (`0x88E`) | `0x88E000` – `0x8BFBBF` | 1 088 B | `FF D8 FF E0` (SOI) → `FF D9` (EOI) |
| **`X24.PDF`** | **16** (`0x49F00`–`0x49FFF`) | `BC 22 03 00` = **205 500 B** | `51` blk, blk `2 240` (`0x8C0`) | `0x8C0000` – `0x8F22BB` | 3 396 B | `25 50 44 46 2D` (`%PDF-`) → `25 25 45 4F 46 0A` (`%%EOF\n`) |
| **`D79.JPG`** | **17** (`0x4A000`–`0x4A0FF`) | `EE BE 05 00` = **376 558 B** | `92` blk, blk `2 291` (`0x8F3`) | `0x8F3000` – `0x94EEED` | 274 B | `FF D8 FF E0` (SOI) → `FF D9` (EOI) |

*(Chú ý: Block `73` của Bảng Inode chứa vừa khít 16 inode từ `1` đến `16` tại `0x49000`–`0x49FFF`; sang Inode `17` nhảy sang đầu Block `74` tại `0x4A000`!)*

### 7.2. Bảng chữ ký nhận dạng (Magic Bytes — dùng cho Case 2 & Case 3)
* **JPEG (`.JPG`):** Đầu `FF D8 FF` — Cuối `FF D9`
* **PNG (`.PNG`):** Đầu `89 50 4E 47 0D 0A 1A 0A` — Cuối `49 45 4E 44 AE 42 60 82` (`IEND` + CRC)
* **PDF (`.PDF`):** Đầu `25 50 44 46 2D` (`%PDF-`) — Cuối `25 25 45 4F 46` (`%%EOF`)
* **TXT (`.TXT`):** Kích thước nhỏ (`< 600 B`), toàn bộ byte là ký tự văn bản ASCII/UTF-8 in được.
