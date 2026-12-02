# BÁO CÁO ĐỒ ÁN GIỮA KỲ
## PHỤC HỒI DỮ LIỆU TRÊN HỆ THỐNG TẬP TIN EXT4

| Mục | Thông tin |
| :--- | :--- |
| **Môn học** | An toàn và phục hồi dữ liệu |
| **Mã nhóm** | `DSO9642` |
| **Hệ thống tập tin được giao** | **Ext4** (`512 MiB`, `block_size = 4 096 B`, `^metadata_csum`) |
| **Thành viên thực hiện** | 1. **Trần Đại Hiệp** — MSSV: `23120256`<br>2. **Nguyễn Mạnh Hiền** — MSSV: `23120253` |
| **Phần cộng điểm đăng ký** | Sửa ảnh trên bản sao (`--repair` cho Tình huống 1, 2, 3, `ext`) và tự làm hỏng / tự phục hồi **`ext-root`** (`mo_rong.json`) |

---

## MỤC LỤC

1. [Chương 1 — Cấu trúc hệ thống tập tin Ext4](#chương-1--cấu-trúc-hệ-thống-tập-tin-ext4)
2. [Chương 2 — Tình huống 1: Sai tham số Superblock](#chương-2--tình-huống-1-sai-tham-số-superblock)
3. [Chương 3 — Tình huống 2: Sai Directory Entry](#chương-3--tình-huống-2-sai-directory-entry)
4. [Chương 4 — Tình huống 3: Sai chuỗi vị trí (Phân mảnh JPEG)](#chương-4--tình-huống-3-sai-chuỗi-vị-trí-phân-mảnh-jpeg)
5. [Chương 5 — Phần cộng điểm: Tình huống mở rộng `ext-root` & `--repair`](#chương-5--phần-cộng-điểm-tình-huống-mở-rộng-ext-root--repair)
6. [Phụ lục — Kiểm thử, SHA-256 & Phân công công việc](#phụ-lục--kiểm-thử-sha-256--phân-công-công-việc)

---

## Chương 1 — Cấu trúc hệ thống tập tin Ext4

> **Ghi chú phạm vi:** Chương này chỉ trình bày các cấu trúc và các trường byte **thực sự được sử dụng** trong chương trình đọc và phục hồi Ext4 của nhóm (theo giáo trình *Cấu trúc hệ thống tập tin Ext4*, quy ước **Little-Endian**).

### 1.1. Bố cục tổng thể và chuỗi định vị dữ liệu

Một phân vùng Ext4 (`512 MiB = 131 072 block × 4 096 B`) được chia thành nhiều **Block Group (BG)** có kích thước bằng nhau (`BG 0..BG 3`, mỗi nhóm `32 768 block = 128 MiB`). Đường dẫn truy xuất một tập tin từ đầu ảnh đĩa tuân theo chuỗi 5 tầng:

```text
[Boot Padding: 0x000–0x3FF]
       │
       ▼
[1. Superblock @ 0x400] ──► block_size, group_count, s_desc_size, s_inodes_per_group, s_inode_size
       │  gdt_offset = (s_first_data_block + 1) × block_size
       ▼
[2. GDT @ 0x1000]       ──► GDT[g]: bg_block_bitmap, bg_inode_bitmap, bg_inode_table
       │  g = (ino − 1) div s_inodes_per_group ; i = (ino − 1) mod s_inodes_per_group
       │  inode_off = bg_inode_table × block_size + i × s_inode_size
       ▼
[3. Inode (256 B)]      ──► i_mode, i_size, i_links_count, i_dtime, i_block (60 B)
       │  read_extents(i_block): eh_magic = 0xF30A → danh sách Leaf (ee_block, ee_len, ee_start)
       ▼
[4. Data Blocks]        ──► Thư mục: đọc Directory Entry (tên → inode con)
                        ──► Tập tin: ghép theo ee_block, cắt chuẩn đúng i_size byte
```

### 1.2. Boot Padding (`0x000` – `0x3FF`)

Vùng đệm đầu tiên dài cố định `1 024 B` (`0x400`) dành cho trình nạp khởi động (chứa toàn `0x00`), đảm bảo **Primary Superblock luôn nằm cố định tại offset `0x400`**:
- Khi `block_size = 1 024 B`: Boot chiếm trọn Block 0, Superblock nằm ở Block 1 → `s_first_data_block = 1`, GDT bắt đầu ở Block 2 (`0x800`).
- Khi `block_size ≥ 2 048 B` (ảnh của nhóm là `4 096 B`): Boot và Superblock nằm chung trong Block 0 → `s_first_data_block = 0`, GDT bắt đầu ở Block 1 (`0x1000`).

### 1.3. Superblock (`0x400` – `0x7FF`, Slide 12–14)

Superblock dài `1 024 B`, lưu toàn bộ tham số hình học của phân vùng. Các trường thực sự được sử dụng:

| Offset trong SB | Offset tuyệt đối | Tên trường | Kích thước | Vai trò trong chương trình |
| :---: | :---: | :--- | :---: | :--- |
| `+0x00` | `0x400` | `s_inodes_count` | 4 B | Tổng số Inode toàn phân vùng (`32 768`) |
| `+0x04` / `+0x150` | `0x404` / `0x550` | `s_blocks_count_lo / hi` | 4 B + 4 B | Tổng số block 64-bit (`131 072`); kiểm chứng với kích thước ảnh |
| `+0x0C` | `0x40C` | `s_free_blocks_count_lo` | 4 B | Cập nhật lại khi `--repair` Tình huống 3 |
| `+0x14` | `0x414` | `s_first_data_block` | 4 B | Block đầu của BG 0 (`0` khi `bs ≥ 2 048`, `1` khi `bs = 1 024`) |
| `+0x18` | `0x418` | `s_log_block_size` | 4 B | `block_size = 1 024 << s_log_block_size` (`2 → 4 096 B`) |
| `+0x20` | `0x420` | `s_blocks_per_group` | 4 B | Số block/nhóm (`32 768`) → tính `group_count` |
| `+0x28` | `0x428` | `s_inodes_per_group` | 4 B | Số inode/nhóm (`8 192`) → đổi số Inode sang `(g, i)` |
| `+0x38` | `0x438` | `s_magic` | 2 B | Chữ ký Ext4 cố định **`0xEF53`** (byte trên đĩa: `53 EF`) |
| `+0x54` | `0x454` | `s_first_ino` | 4 B | Inode không dành riêng đầu tiên (`11`); lọc inode hệ thống ở Case 2 |
| `+0x58` | `0x458` | `s_inode_size` | 2 B | Kích thước 1 Inode (`256 B`) |
| `+0x60` | `0x460` | `s_feature_incompat` | 4 B | Cờ `0x02` (`FILETYPE`), `0x40` (`EXTENTS`), `0x80` (`64BIT`), `0x200` (`FLEX_BG`) |
| `+0x64` | `0x464` | `s_feature_ro_compat` | 4 B | Cờ `0x01` (`SPARSE_SUPER`), tắt `0x400` (`^metadata_csum`) |
| `+0x68` | `0x468` | `s_uuid` | 16 B | Định danh 128-bit duy nhất của phân vùng — đối chiếu Backup SB ở Case 1 |
| `+0xE0` | `0x4E0` | `s_journal_inum` | 4 B | Số Inode của Journal (`8`) — loại trừ vùng Journal ở `ext-root` |
| `+0xFE` | `0x4FE` | `s_desc_size` | 2 B | Kích thước 1 dòng GDT (`64 B` khi bật cờ `64BIT`, ngược lại `32 B`) |

**Cơ chế sao lưu `SPARSE_SUPER`:** Backup Superblock được đặt ngay đầu Block Group `1` và các nhóm có chỉ số là lũy thừa của `3, 5, 7` (`BG 1, BG 3, BG 5, BG 7, BG 9...`). Khác với Primary SB, **Backup Superblock không có `0x400` byte Boot Padding**, nên offset bắt đầu của nó luôn chia hết cho `block_size`.

### 1.4. Group Descriptor Table (GDT) & Bitmap (Slide 17–20)

- **GDT** bắt đầu tại `gdt_offset = (s_first_data_block + 1) × block_size` (`0x1000`). Dòng mô tả nhóm `g` nằm tại `gdt_offset + g × s_desc_size`.
- Vì ảnh bật cờ **`FLEX_BG`**, bitmap và bảng Inode của cả 4 nhóm được gom đặt liền kề trong BG 0 → **bắt buộc tra địa chỉ trực tiếp từ GDT**.

| Offset trong Descriptor | Trường | Kích thước | Ý nghĩa sử dụng |
| :---: | :--- | :---: | :--- |
| `+0x00` / `+0x20` | `bg_block_bitmap_lo / hi` | 4 B + 4 B | Block chứa Block Bitmap của nhóm (dùng cho `--repair` Case 3) |
| `+0x04` / `+0x24` | `bg_inode_bitmap_lo / hi` | 4 B + 4 B | Block chứa Inode Bitmap của nhóm (quét Inode mồ côi Case 2) |
| `+0x08` / `+0x28` | `bg_inode_table_lo / hi` | 4 B + 4 B | Block bắt đầu bảng Inode của nhóm |
| `+0x0C` | `bg_free_blocks_count_lo` | 2 B | Số block trống (cập nhật khi `--repair` Case 3) |
| `+0x0E` | `bg_free_inodes_count_lo` | 2 B | Số inode trống (kiểm chứng `s_inodes_per_group` ở Case 1) |
| `+0x10` | `bg_used_dirs_count_lo` | 2 B | Số thư mục trong nhóm (xác nhận BG 1 trống ở Case 1) |

- **Bitmap (Block Bitmap & Inode Bitmap):** Mỗi block bitmap dài `block_size` byte = **`8 × block_size` bit** (`32 768` bit với `4 KiB`). Bit được đọc từ **LSB (bit 0) sang MSB (bit 7)**: vị trí cục bộ `k` nằm tại byte `k >> 3`, bit `k & 7` (`1` = đã cấp phát, `0` = trống). Đây cũng là giới hạn vật lý khiến `s_blocks_per_group ≤ 8 × block_size`.

### 1.5. Inode & Cây Extent (Slide 23–31)

- Inode đánh số từ **1** (Inode `2` luôn là thư mục gốc `/`; Inode `8` là Journal; Inode `11` là `lost+found`). Công thức định vị Inode số `n`:
  $$g = \lfloor (n - 1) / \text{s\_inodes\_per\_group} \rfloor, \quad i = (n - 1) \bmod \text{s\_inodes\_per\_group}$$
  $$\text{offset}(n) = \text{bg\_inode\_table}[g] \times \text{block\_size} + i \times \text{s\_inode\_size}$$
- **Các trường Inode thực sự dùng:** `i_mode` (`+0x00`, 2 B: mặt nạ `0xF000` cho `0x4000` thư mục `S_IFDIR`, `0x8000` tập tin `S_IFREG`), `i_size_lo / i_size_high` (`+0x04` / `+0x6C`, 4 B + 4 B), `i_dtime` (`+0x14`, 4 B: thời điểm xóa), `i_links_count` (`+0x1A`, 2 B), `i_blocks_lo` (`+0x1C`, 4 B: số sector `512 B`), `i_flags` (`+0x20`, 4 B: cờ `0x80000` dùng Extent), `i_block` (`+0x28`, 60 B), `i_extra_isize` (`+0x80`, 2 B).
- **Cây Extent (`i_block`, 60 B):** Gồm **Extent Header (12 B)** (`eh_magic = 0xF30A`, `eh_entries`, `eh_max = 4`, `eh_depth`) và tối đa 4 mục (`12 B/mục`):
  - Khi `eh_depth == 0`: mỗi mục là **Extent Leaf** (`ee_block` 4 B, `ee_len` 2 B — bit 15 là cờ *unwritten*, `ee_start_hi` 2 B + `ee_start_lo` 4 B ghép thành số block vật lý 48-bit).
  - Khi `eh_depth > 0`: mỗi mục là **Extent Index** (`ei_leaf_lo / hi`) trỏ tới block con 4 KiB có cấu trúc Extent Node tương tự, được hàm `read_extents` duyệt đệ quy xuống tới tầng lá.

### 1.6. Directory Entry (Slide 35)

Trong block dữ liệu của thư mục, các Directory Entry xếp nối tiếp theo độ dài biến thiên `rec_len`:

| Offset | Trường | Size | Ý nghĩa sử dụng |
| :---: | :--- | :---: | :--- |
| `+0x00` | `inode` | 4 B | Số Inode mục tiêu (`0` = entry đã xóa / mất liên kết ở Case 2) |
| `+0x04` | `rec_len` | 2 B | Bước nhảy sang entry kế tiếp (entry cuối mở rộng tới hết block) |
| `+0x06` | `name_len` | 1 B | Độ dài tên tập tin/thư mục |
| `+0x07` | `file_type` | 1 B | `1` = tập tin thường (`FT_REG_FILE`), `2` = thư mục (`FT_DIR`), `0xDE` = checksum tail |
| `+0x08` | `name` | `name_len` B | Tên ASCII (không kết thúc bằng `NULL`) |

---

## Chương 2 — Tình huống 1: Sai tham số Superblock

### 2.1. Chẩn đoán hiện trạng ảnh `DSO9642/case1.img`

Đọc vùng Primary Superblock tại `0x400` và Backup Superblock BG 1 tại `0x8000000` trên ảnh `DSO9642/case1.img` (dung lượng `536 870 912 B = 512 MiB`):

```text
-- Primary Superblock (0x400 – 0x43F) --
00000400  00 80 00 00 00 00 02 00 99 19 00 00 29 E6 01 00  | inodes=32768, blocks=131072
00000410  EE 7F 00 00 00 00 00 00 [03 00 00 00] 02 00 00 00 | first_data=0, s_log_block_size=3 (SAI)
00000420  [00 00 01 00] 00 80 00 00 [80 23 00 00] 00 00 00 00 | bpg=65536 (SAI), ipg=9088 (SAI)
00000430  90 CC D9 6A 00 00 FF FF [53 EF] 01 00 01 00 00 00 | s_magic=0xEF53

-- UUID tại 0x468 (16 byte còn nguyên) --
00000460  C2 02 00 00 6B 00 00 00 [32 79 19 5D B6 BD 4D 99]
00000470  [AA 53 0B E9 90 DF 78 67] 4C 41 42 5F 45 58 54 34 | LAB_EXT4

-- Backup Superblock BG 1 (0x8000000 – 0x800003F) --
08000010  EF 7F 00 00 00 00 00 00 [03 00 00 00] 02 00 00 00 | Bị phá đồng bộ: log_bs=3
08000020  [00 00 01 00] 00 80 00 00 [80 23 00 00] 00 00 00 00 | Bị phá đồng bộ: bpg=65536, ipg=9088
08000030  90 CC D9 6A 00 00 FF FF [53 EF] 00 00 01 00 00 00 | magic=0xEF53, khớp UUID tại 0x8000068
```

Kiểm chứng mâu thuẫn trên từng trường:

| Offset | Trường | Giá trị trên đĩa | Mâu thuẫn toán học / vật lý phát hiện được | Giá trị đúng |
| :---: | :--- | :---: | :--- | :---: |
| `0x418` | `s_log_block_size` | `3` (`8 192 B`) | `131 072 × 8 192 = 1 GiB ≠ 512 MiB`; đọc GDT tại `0x2000` toàn byte `0x00` | **`2`** (`4 096 B`) |
| `0x420` | `s_blocks_per_group` | `65 536` | Vượt giới hạn vật lý Block Bitmap `8 × 4 096 = 32 768`; Backup SB BG 1 nằm ở block `32 768` | **`32 768`** |
| `0x428` | `s_inodes_per_group` | `9 088` | `32 768 / 9 088 = 3.6056` (không chia hết); khoảng cách Inode Table GDT là `512 block = 8 192` inode | **`8 192`** |

**Dẫn chứng thực địa GDT (`0x1000`) & Inode 2 (`0x49100`) khi dùng `block_size = 4 096 B`:**
```text
00001000  41 00 00 00 45 00 00 00 49 00 00 00 ...  | BG 0: bb=65, ib=69, it=73 (0x49000)
00001040  42 00 00 00 46 00 00 00 49 02 00 00 BF 7F 00 20 | BG 1: bb=66, ib=70, it=585, free_ino=0x2000 (8192)
00049100  ED 41 00 00 00 10 00 00 ...              | Inode 2: i_mode=0x41ED (S_IFDIR), i_size=4096
00049120  00 00 08 00 00 00 00 00 0A F3 01 00 ...  | eh_magic=0xF30A, ee_len=1, ee_start=0x0849 (blk 2121)
```

### 2.2. Cơ sở lý thuyết khôi phục

Vì cả Primary SB lẫn mọi Backup SB đều bị sửa sai đồng bộ 3 trường trên, không thể sao chép giá trị từ Backup SB. Bản chất giải pháp là **kiểm toán ngược từ cấu trúc thật trên đĩa theo chuỗi phụ thuộc**:

1. **Cô lập `(block_size, s_inode_size)` qua Inode 2:** Inode 2 (`/`) luôn nằm cố định tại đầu bảng Inode của BG 0 (vị trí thứ 2, ngay sau Inode 1), **không phụ thuộc** vào `s_blocks_per_group`, `s_inodes_per_group` hay `s_desc_size`. Với mỗi ứng viên `log_bs ∈ {sb, 2, 1, 0}` (`bs ∈ {4096, 2048, 1024}`), chỉ duy nhất giá trị thật mới mở thông suốt 4 tầng: `GDT[0]` hợp lệ → `Inode 2` là `S_IFDIR` có Extent `0xF30A` → `Root Directory Block` có 2 entry đầu là `"."` và `".."` cùng trỏ về Inode `2`. Từ `block_size` suy ngay `s_first_data_block` và `s_blocks_count = img_size // block_size`.
2. **Xác nhận `s_desc_size` qua `GDT[1]`:** Đọc thử phần tử kế tiếp `GDT[1]` với bước nhảy `64 B` và `32 B`; nếu đoán nhầm `32 B` trên đĩa 64-bit, `GDT[1]` rơi vào nửa sau toàn `0x00` của `GDT[0]`.
3. **Đo `s_blocks_per_group` bằng tọa độ vật lý của Backup Superblock:** Dù nội dung 3 trường trong Backup SB bị phá, **tọa độ của nó trên đĩa không đổi**. Theo `SPARSE_SUPER`, Backup SB đầu tiên luôn nằm ngay đầu BG 1 (offset chia hết cho `block_size`, khớp magic `0xEF53` tại `+0x38` và 16-byte `UUID` tại `+0x68`). Do đó:
   $$\text{s\_blocks\_per\_group} = \text{blk}(\text{Backup SB}_1) - \text{s\_first\_data\_block}, \quad \text{group\_count} = \left\lceil \frac{\text{blocks\_count} - \text{first\_data}}{\text{s\_blocks\_per\_group}} \right\rceil$$
4. **Suy `s_inodes_per_group` bằng kiểm chứng chéo GDT:** Khi đã biết `group_count = 4`, đọc trọn bảng `GDT[0..3]` và đối chiếu 3 nguồn độc lập:
   - Bước nhảy Inode Table (chế độ `FLEX_BG`): $(585 - 73) \times 4096 / 256 = 8192$.
   - Số inode trống của BG 1 chưa dùng (`used_dirs = 0`): `BG1.bg_free_inodes_count_lo = 8192`.
   - Phép chia tổng inode: `32768 // 4 = 8192`.

### 2.3. Thuật toán (Giả mã) và Hạn chế

```text
HÀM check_superblock(img, sb):
  1. Tìm (true_log_bs, true_inode_size):
     Thử log_bs ∈ (sb.log_bs, 2, 1, 0) và isz ∈ (sb.inode_size, 256, 128, 512):
       Tính gdt_off; đọc 32 B đầu GDT[0]; kiểm tra (bb0, ib0, it0) ∈ (0, total_blks)
       Đọc Inode 2 tại it0*bs + isz → kiểm tra S_IFDIR, Extent 0xF30A, Root Dir có '.'/'..' = 2
  2. Chốt first_data = (1 nếu bs==1024 ngược lại 0), blocks_count = img_size // bs.
  3. Kiểm tra s_desc_size (64 vs 32) bằng tính hợp lệ của GDT[1].
  4. Quét toàn đĩa tìm magic 0xEF53 tại sb_off + 0x38 thỏa sb_off % bs == 0 và khớp UUID (+0x68):
       Nếu có Backup SB: bpg = backup_blk[0] - first_data; group_count = ceil((blocks - first_data)/bpg)
       Ngược lại (1 group): đếm số dòng GDT hợp lệ → group_count; bpg = min(8*bs, ceil(...))
  5. Đọc GDT[0..group_count-1]; đối chiếu stride_ipg, BG1.free_inodes và inodes_count // group_count → ipg.
  6. So sánh toàn bộ 9 trường Nhóm 1 (raw != true) → trả về (truong_hong, backup_offsets).

HÀM recover_case1(img, out):
  Gọi check_superblock → cập nhật các trường sai trên dict sb trong RAM (không sửa đĩa)
  Duyệt cây thư mục từ Inode 2 bằng tham số chuẩn → trích xuất toàn bộ tập tin.
```

- **Hạn chế:** (1) Giả định phân vùng không sử dụng `SPARSE_SUPER2` tùy chỉnh (đặt Backup SB ở nhóm khác BG 1); (2) Giả định Inode 2 và GDT[0] còn nguyên vẹn để làm mỏ neo kiểm chứng hình học.

### 2.4. Kết quả thực nghiệm trên `DSO9642/case1.img`

Chạy trong `0.287 s`, nhật ký `output/logs/case1.jsonl` ghi nhận tìm thấy Backup SB tại `0x8000000` (`blk=32768`) và `0x18000000` (`blk=98304`), tự động phát hiện và khôi phục đúng 3 trường `0x418: 3→2`, `0x420: 65536→32768`, `0x428: 9088→8192`, trích xuất đầy đủ **5/5 tập tin**:

| Tập tin | Inode (Offset) | Kích thước | SHA-256 (khớp `output/recovered/case1/SHA256SUMS`) |
| :--- | :---: | :---: | :--- |
| `DATA/E13.PNG` | `14` (`0x49d00`) | `279 625 B` | `54af3891d8044401190d78e8cbbf8049e3c6ff3d6fffbe8372501036e001d1d1` |
| `DATA/Q64.JPG` | `15` (`0x49e00`) | `181 314 B` | `a6939f072abd9a111bc3a2cc2260085eeff5675db3792fb1174c1e20dc8e22d7` |
| `DATA/Q78.TXT` | `16` (`0x49f00`) | `226 B` | `b73900681609aea782aa08f760e39a7928a777b33b76045ee0db02fe233b0b19` |
| `DATA/T05.PDF` | `17` (`0x4a000`) | `177 678 B` | `b8065280ab589b5db1ff1766e7dc2ab125792ff050c707928fc15a121aa212f6` |
| `DATA/M66.JPG` | `18` (`0x4a100`) | `286 700 B` | `d9557045b27a0e3aec4e0a7510671a79a3188226b9b80bf674b7a7319add5b42` |

---

## Chương 3 — Tình huống 2: Sai Directory Entry

### 3.1. Chẩn đoán hiện trạng ảnh `DSO9642/case2.img`

Trên `DSO9642/case2.img`, Superblock và GDT hoàn toàn nguyên vẹn (`block_size = 4 096 B`). Duyệt Inode 2 (`/`) → thư mục `DATA` (Inode `13` tại `0x49C00`) → block thư mục `2159` (`0x86F000`):

```text
-- Directory Block của DATA (0x86F000 – 0x86F06F) --
0086F000  0D 00 00 00 0C 00 01 02 2E 00 00 00 02 00 00 00 | "." (ino=13), ".." (ino=2)
0086F010  0C 00 02 02 2E 2E 00 00 [00 00 00 00] 10 00 07 01 | 0x86F018: inode=0 (MẤT LIÊN KẾT)
0086F020  46 32 36 2E 50 4E 47 00 [00 00 00 00] 10 00 07 01 | "F26.PNG" | 0x86F028: inode=0
0086F030  4E 36 37 2E 54 58 54 00  10 00 00 00  10 00 07 01 | "N67.TXT" | 0x86F038: ino=16 (O85.PDF)
0086F040  4F 38 35 2E 50 44 46 00 [00 00 00 00] 10 00 07 01 |           | 0x86F048: inode=0
0086F050  52 35 33 2E 4A 50 47 00  12 00 00 00  A8 0F 07 01 | "R53.JPG" | 0x86F058: ino=18 (N05.JPG)
0086F060  4E 30 35 2E 4A 50 47 00 00 00 00 00 00 00 00 00

-- Inode Bitmap BG 0 (block 69 @ 0x45000) --
00045000  FF FF 03 00 00 00 ...  | 18 bit đầu bật = 1 → Inode 1..18 đang được cấp phát
```

- Các Inode được cây thư mục tham chiếu bình thường: `referenced = {2, 11, 13, 16, 18}`.
- Trừ bỏ Inode hệ thống `1..10` (`< s_first_ino = 11`) và tập `referenced`, trên `Inode Bitmap` còn lại đúng **4 Inode "mồ côi"**: `12, 14, 15, 17`. Soi cấu trúc và nội dung từng Inode:

| Inode (Offset) | `i_size` | Extent (`ee_start`, `ee_len`) | 8 byte đầu (Magic Bytes) | Phân loại |
| :---: | :---: | :---: | :--- | :--- |
| `12` (`0x49b00`) | `131 072 B` | `(2127, 32)` | `00 00 00 00 00 00 00 00` | **Loại bỏ** (Inode đệm nhiễu, không thuộc định dạng nào) |
| `14` (`0x49d00`) | `211 148 B` | `(2160, 52)` | `89 50 4E 47 0D 0A 1A 0A` (+ `IEND`) | **PNG** → khớp `DATA/F26.PNG` |
| `15` (`0x49e00`) | `268 B` | `(2212, 1)` | `54 61 69 20 6C 69 65 75` (`"Tai lieu"`) | **TXT** (UTF-8 in được) → khớp `DATA/N67.TXT` |
| `17` (`0x4a000`) | `147 973 B` | `(2263, 37)` | `FF D8 FF E0 00 10 4A 46` (+ `FF D9`) | **JPG** → khớp `DATA/R53.JPG` |

### 3.2. Cơ sở lý thuyết khôi phục

Trong Ext4, **tên tập tin** (nằm trong Directory Entry) và **siêu dữ liệu + vị trí dữ liệu** (nằm trong Inode) được lưu tách biệt. Khi trường `inode` của Directory Entry bị xóa về `0`:
- Bản thân Inode, Extent Tree, dữ liệu file và bit cấp phát trong `Inode Bitmap` **vẫn còn nguyên** (`i_links_count > 0`, `i_dtime == 0`, khác hoàn toàn với thao tác xóa thật `rm` vốn đặt `i_links_count = 0` và ghi `i_dtime != 0`).
- Bản chất bài toán là **tìm phần bù giữa 2 tập hợp**:
  $$\text{Orphans} = \{ n \ge \text{s\_first\_ino} \mid \text{InodeBitmap}[n] = 1 \} \setminus \text{Referenced}$$
- Sau đó đối chiếu **phần mở rộng của tên file bị đứt liên kết** với **chữ ký nội dung (Magic Bytes đầu + dấu kết thúc cuối)** của từng Inode mồ côi:
  - `JPG`: đầu `FF D8 FF`, cuối chứa `FF D9` (EOI).
  - `PNG`: đầu `89 50 4E 47 0D 0A 1A 0A`, cuối chứa chunk `IEND AE 42 60 82`.
  - `PDF`: đầu `%PDF-`, cuối chứa `%%EOF`.
  - `TXT`: kích thước `1..4 096 B`, không có byte `0x00`, giải mã UTF-8 hợp lệ toàn ký tự in được.

### 3.3. Thuật toán (Giả mã) và Hạn chế

```text
HÀM match_orphan_inodes(img, sb, gdt, block_size):
  1. Duyệt DFS từ Inode 2 (bật include_zero=True khi đọc Directory Entry):
       Nếu ent.inode != 0: thêm vào tập referenced; nếu là thư mục thì đệ quy.
       Nếu ent.inode == 0 và có tên file: lưu (path, ent.offset, đuôi_file) vào broken_entries.
  2. Quét từng bit = 1 trong Inode Bitmap của mọi Block Group:
       Tính số ino; bỏ qua nếu ino < s_first_ino hoặc ino ∈ referenced.
       Đọc Inode: chỉ giữ tập tin thường (S_IFREG) chưa xóa thật (links > 0, dtime == 0).
       Đọc dữ liệu qua read_file_data → nhận diện định dạng fmt bằng detect_file_format(data).
       Nếu fmt != None: đưa vào valid_orphans (tự động loại Inode nhiễu như Inode 12).
  3. Ghép 1-1 mỗi phần tử trong broken_entries với valid_orphans có fmt == đuôi_file (mỗi inode dùng 1 lần).
  4. Trả về (broken_entries, all_orphans, matched).
```

- **Hạn chế:** (1) Nếu có từ 2 tập tin mất liên kết trở lên **trùng cùng phần mở rộng** (ví dụ cùng `.JPG`), tiêu chí magic bytes không phân biệt được tên nào thuộc ảnh nào (cần bổ sung siêu dữ liệu EXIF hoặc dấu thời gian `mtime`/`crtime`); (2) Chỉ bắt các entry bị xóa `inode = 0`, chưa xử lý trường hợp tráo chéo 2 số inode khác `0` cho nhau.

### 3.4. Kết quả thực nghiệm trên `DSO9642/case2.img`

Chạy trong `0.016 s`, log `output/logs/case2.jsonl` ghi nhận loại bỏ Inode `12` (`LOAI_BO`) và ghép chính xác **3/3 tập tin**:

| Tập tin | Offset Dirent (`inode=0`) | Inode ghép (Offset) | Kích thước | SHA-256 (khớp `output/recovered/case2/SHA256SUMS`) |
| :--- | :---: | :---: | :---: | :--- |
| `DATA/F26.PNG` | `0x86f018` | `14` (`0x49d00`) | `211 148 B` | `1f03471331c25eb70d697e2a191a7ac01f7f9b00e11a1dc44d36cfde92fe5df3` |
| `DATA/N67.TXT` | `0x86f028` | `15` (`0x49e00`) | `268 B` | `5a5af3e7ed5f02f846b3c4c88ade0848a39e47fc81054e1e63e60ca953470ec4` |
| `DATA/R53.JPG` | `0x86f048` | `17` (`0x4a000`) | `147 973 B` | `b60147749059dee218270414b931832f2f6e2d69557224e37edfcf293d2b9247` |

---

## Chương 4 — Tình huống 3: Sai chuỗi vị trí (Phân mảnh JPEG)

### 4.1. Chẩn đoán hiện trạng ảnh `DSO9642/case3.img`

Duyệt 5 tập tin trong `DATA/` trên `DSO9642/case3.img`, phát hiện duy nhất **`DATA/A68.JPG`** (Inode `18` tại `0x4A100`) bị cắt chuỗi Extent:

```text
-- Inode 18: DATA/A68.JPG (0x4A100 – 0x4A14F) --
0004A100  A4 81 00 00 [F3 7D 05 00] ...           | i_size = 0x057DF3 = 359 923 B (cần ceil = 88 block)
0004A110  ... 01 00 [C0 02 00 00]                 | i_blocks_lo = 0x2C0 = 704 sector (= 88 block)
0004A120  00 00 08 00 00 00 00 00 0A F3 [01 00] 04 00 00 00 | eh_magic=0xF30A, eh_entries=1
0004A130  00 00 00 00 00 00 00 00 [01 00] 00 00 [02 09 00 00] | ee_len=1 (CHỈ CÒN 1 BLOCK), ee_start=0x0902 (2306)
0004A140  00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 | Extent thứ 2 đã bị xóa sạch!

-- Block 2306 @ 0x902000 (Đầu mảnh 1 — Header JPEG hợp lệ) --
00902000  FF D8 FF E0 00 10 4A 46 49 46 ...       | SOI (FF D8) + APP0 JFIF

-- Block 2365 @ 0x93D000 (Block lỗi đầu tiên — chứa dữ liệu rác chen giữa) --
0093D000  60 B0 FB D8 49 A7 4D 4B FB 10 54 ...    | Xuất hiện marker FF xx vi phạm byte-stuffing JPEG

-- Block 2435 quanh offset 0x983DF1 (Kết thúc mảnh 2 — khớp EOI FF D9) --
00983DF0  47 [FF D9] 00 00 00 00 00 00 00 00 ...  | Tại tail_off = (359923 - 2) mod 4096 = 3569 (0xDF1)
```

### 4.2. Cơ sở lý thuyết khôi phục

Khi metadata Ext4 chỉ còn lưu **block đầu (`start_blk = 2306`)** và **kích thước thật (`size = 359 923 B → need = 88 block`)**, đồng thời ảnh bị tách làm **2 mảnh** cách nhau một khoảng rác dài `gap` block (`1 ≤ gap ≤ 64`):

```text
Block: 2306 ───── Mảnh 1 (len1 = 59) ─────► 2364 │ 2365 ── Rác (gap = 42) ──► 2406 │ 2407 ── Mảnh 2 (len2 = 29) ──► 2435
```

Về bản chất, toàn bộ bài toán được quy về **xác định chính xác 2 ẩn số nguyên `(gap, len1)`** *(từ đó suy ngay `len2 = need − len1` và `start2 = start_blk + len1 + gap`)* dựa trên 3 tính chất chuẩn ITU-T T.81 (Baseline JPEG):

1. **Xác định `gap` bằng dấu kết thúc EOI (`FF D9`) và phần dư kích thước:**
   - Hai byte cuối của mọi tập tin JPEG là `FF D9`. Do mảnh 1 + mảnh 2 dài đúng `need` block nên block cuối cùng của ảnh phải là `end_blk = start_blk + need − 1 + gap`, và `FF D9` phải nằm chính xác tại vị trí `tail_off = (size − 2) mod block_size` (`3569 = 0xDF1`).
   - Quét nhanh `gap = 1..64` (mỗi bước chỉ đọc 2 byte), tìm ra ứng viên duy nhất tại **`gap = 42`** (`end_blk = 2435`, offset `0x983DF1`).
2. **Thu hẹp khoảng `len1` bằng quy tắc byte-stuffing JPEG (`FF 00`):**
   - Trong luồng entropy nén Huffman (sau marker `SOS`), mọi byte `0xFF` thuộc dữ liệu bắt buộc phải được chèn thêm `0x00` ngay sau nó (trừ các marker restart `FF D0..D7` nếu có `DRI`). Ngược lại, dữ liệu rác ngẫu nhiên nhanh chóng làm lộ cặp `FF xx` bất hợp lệ.
   - Quét xuôi từ `start_blk = 2306` tới khi chạm block lỗi đầu tiên (`2365 @ 0x93D000`) cho chặn trên `len1_max = 59`. Quét ngược từ `end_blk = 2435` lùi lại cho chặn trên độ dài mảnh 2 (`len2_max`), thu hẹp `len1` vào đoạn hẹp `[lo..hi]`.
3. **Xác thực tuyệt đối bằng bộ giải mã Huffman Baseline JPEG thuần Python (`jpeg_decoder.py`):**
   - Tự phân tích các marker `SOF0` (kích thước ảnh `739×739`, hệ số lấy mẫu), `DHT` (xây bảng tra nhanh 8-bit Huffman cho DC/AC), `DRI`, `SOS`, rồi giải mã trọn vẹn luồng bit của từng khối MCU (`2 209` MCU).
   - Ghép sai điểm cắt dù chỉ lệch 1 block sẽ làm lệch luồng bit Huffman (gây mã không hợp lệ, `EOB` sai hoặc lệch tổng số MCU). Chỉ duy nhất cặp mảnh thật mới giải mã trọn vẹn đủ `2 209` MCU và kết thúc khít ngay trước `FF D9`.

### 4.3. Thuật toán (Giả mã) và Hạn chế

```text
HÀM reassemble_jpeg_fragments(img, sb, gdt, block_size, max_gap=64):
  1. Duyệt mọi file → chọn file có have < need = ceil(i_size / block_size); gom block các file khác vào occupied.
  2. Đọc blk0 = block(start_blk); parse_jpeg_header(blk0) → lấy sos_off, allow_rst.
     Quét xuôi k = 0..need-1: dừng khi gặp occupied hoặc marker FF xx lỗi (kể cả biên 2 block) → len1_max.
  3. Tính tail_off = (size - 2) % block_size.
     Với gap = 1..max_gap: kiểm tra 2 byte tại end_blk * block_size + tail_off == FF D9 → danh sách eoi_candidates.
  4. Với mỗi (gap, end_blk) trong eoi_candidates:
       Quét ngược từ end_blk tìm len2_max (chặn trên mảnh 2) → đoạn [lo..hi] cho len1.
       Thử len1 từ hi xuống lo: ghép mảnh 1 [start_blk, len1] + mảnh 2 [start_blk+len1+gap, need-len1],
       cắt đúng size byte và gọi validate_jpeg(data) → hợp lệ thì trả về kết quả ngay.
```

- **Hạn chế:** (1) Giới hạn cho ảnh tách đúng 2 mảnh với `gap ≤ 64` block theo phạm vi đề bài; (2) Bộ giải mã hiện hỗ trợ chuẩn phổ biến **Baseline DCT (`SOF0`/`SOF1`)**, chưa hỗ trợ Progressive JPEG (`SOF2`) hoặc mã hóa Arithmetic.

### 4.4. Kết quả thực nghiệm trên `DSO9642/case3.img`

Chạy trong `0.312 s` (tối ưu bằng kỹ thuật cắt mặt nạ `bitbuf & 0xFFFF` trong bộ giải mã Huffman, tránh chậm $O(N^2)$ của số nguyên lớn Python), nhật ký `output/logs/case3.jsonl` xác nhận phục hồi chính xác **`DATA/A68.JPG`**:

| Thuộc tính | Kết quả khôi phục (`DSO9642/case3.img`) |
| :--- | :--- |
| Tập tin & Inode | `DATA/A68.JPG` — Inode `18` (`0x4a100`), `i_size = 359 923 B` (`88 block`) |
| Chuỗi mảnh cuối cùng | **Mảnh 1:** `[2306, 59]` (`0x902000`, 59 block) — **Mảnh 2:** `[2407, 29]` (`0x967000`, 29 block) |
| Khoảng trống `gap` | `42` block (block lỗi đầu tiên: `2365 @ 0x93d000`; EOI tại `2435 @ 0x983df1`) |
| Kiểm chứng giải mã JPEG | Hợp lệ 100%: ảnh **`739 × 739 px`**, giải mã đủ **`2 209` MCU** |
| SHA-256 (`SHA256SUMS`) | `6d8c42523700024d04d43222e4083395f48a18a095704b3631ba36e228e00fd7` |

---

## Chương 5 — Phần cộng điểm: Tình huống mở rộng `ext-root` & `--repair`

### 5.1. Đặc tả tình huống mở rộng `ext-root` và kiểm chứng `--corrupt`

Nhóm lựa chọn tình huống **`ext-root`** (xóa trắng toàn bộ bản ghi Inode `2` — thư mục gốc `/`). Đặc tả `src/mo_rong.json`:

```json
{
  "tinh_huong": "ext-root",
  "he_thong": "ext4",
  "mo_ta": "Ghi 0 toàn bộ bản ghi Inode 2 (thư mục gốc '/') trong bảng inode Group 0; không chạm vùng dữ liệu tập tin.",
  "doi_tuong": { "inode": 2, "thao_tac": "zero" }
}
```

Khi chạy `recover.py --image clean.img --corrupt mo_rong.json --out ext_root.img`, hệ thống chỉ ghi đè `0x00` vào đúng vùng `256 B` tại offset `299 264` (`0x49100`) trên bản sao và sinh tệp `ext_root.img.changes.json`:
```json
[{"offset": 299264, "length": 256, "cau_truc": "Inode 2 (thư mục gốc '/') trong Bảng Inode BG 0"}]
```
Kiểm tra đối chiếu từng byte giữa `clean.img` và `ext_root.img` xác nhận: **30 byte khác nhau nằm gọn trong `[0x49100, 0x49200)`, 0 byte thay đổi ngoài vùng khai báo**, không chạm bất kỳ block dữ liệu nào.

### 5.2. Chẩn đoán & cơ sở lý thuyết phục hồi `ext-root`

Khi Inode `2` tại `0x49100` bị ghi toàn `0x00`, cây thư mục mất hoàn toàn điểm khởi đầu (`--info` đọc `i_mode = 0x0`, không tìm thấy tập tin nào). Tuy nhiên **bản thân Root Directory Block** (`block 2121 @ 0x849000`) và mọi thư mục con (`DATA`, `lost+found`) vẫn còn nguyên vẹn:

```text
-- Inode 2 @ 0x49100 (bị xóa trắng) --
00049100  00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 ...

-- Root Directory Block 2121 @ 0x849000 (vẫn còn nguyên trên đĩa) --
00849000  [02 00 00 00 0C 00 01] 02 2E 00 00 00 [02 00 00 00] | "." (ino=2), ".." (ino=2)
00849010  0C 00 02 02 2E 2E 00 00 0B 00 00 00 14 00 0A 02    | "lost+found" (ino=11)
00849020  6C 6F 73 74 2B 66 6F 75 6E 64 00 00 0C 00 00 00    | "DATA" (ino=12)
```

Bản chất phục hồi quy về **tìm đúng 1 ẩn số là số block `root_blk`** theo 3 bước:
1. **Loại trừ vùng Ext4 Journal (Inode `8`):** Thu thập mọi block thuộc `s_journal_inum` để tránh nhận nhầm bản sao cũ của Root Directory Block lưu trong Journal.
2. **Quét dấu vân tay độc quyền của thư mục gốc `/`:** Trong toàn bộ hệ thống tập tin Ext4, **chỉ duy nhất thư mục gốc `/`** có cả 2 entry đầu tiên `"."` và `".."` đều trỏ về **Inode `2`** (7 byte đầu cố định: `02 00 00 00 0C 00 01`, căn chỉnh theo đầu block).
3. **Kiểm chứng chéo 2 chiều:** Đọc các thư mục con liệt kê trong block ứng viên (`lost+found`, `DATA`) và xác nhận entry `".."` của chúng thực sự trỏ ngược về Inode `2`. Sau khi chốt `root_blk = 2121`, duyệt trực tiếp từng thư mục con bằng `walk_files(..., root_ino=ent["inode"])` để trích xuất toàn bộ tập tin.

### 5.3. Kết quả thực nghiệm `ext-root` & Chức năng sửa ảnh `--repair`

- **Phục hồi `ext_root.img` (`--case ext`):** Tìm chính xác `root_block = 2121` (`0x849000`, `thu_muc_con_hop_le = 2`), trích xuất đủ **5/5 tập tin** khớp **100% SHA-256** với đáp án gốc `clean.json` (log tại `output/logs/ext_root.jsonl`).
- **Chức năng `--repair` (đăng ký cho Tình huống 1, 2, 3 và hỗ trợ cả `ext`):** Mọi thao tác sửa đều thực hiện trên bản sao `img.sao_chep(anh_moi)`, tuyệt đối không ghi lên ảnh gốc:

| Tình huống `--repair` | Cấu trúc được ghi sửa trên bản sao | Kiểm chứng đọc lại bằng `--info` |
| :---: | :--- | :--- |
| **`1`** (`repair_case1`) | Ghi đúng các trường hỏng (`+0x18`, `+0x20`, `+0x28`) tại **Primary SB (`0x400`) + mọi Backup SB** (`0x8000000`, `0x18000000`) | Đọc đủ **5/5** tập tin, `cluster_size = 4096` |
| **`2`** (`repair_case2`) | Ghi lại 4 byte `inode` vào 3 Directory Entry mất liên kết | Đọc đủ **5/5** tập tin, khớp SHA-256 |
| **`3`** (`repair_case3`) | Ghi `eh_entries = 2` + 2 Leaf Extent, cập nhật `i_blocks_lo`, bật lại bit `1` trên Block Bitmap và cập nhật bộ đếm free blocks trong GDT & Superblock | Đọc đủ **5/5** tập tin, khớp SHA-256 |
| **`ext`** (`repair_ext_root`) | Tái tạo đầy đủ 256 B của **Inode 2** (`i_mode = 0x41ED`, `i_size = 4096`, `i_links_count = 2 + subdirs`, `i_flags = 0x80000`, Extent Header + Leaf trỏ `root_blk`, `i_extra_isize = 32`) | Đọc đủ **5/5** tập tin, khớp SHA-256 |

---

## Phụ lục — Kiểm thử, SHA-256 & Phân công công việc

### A. Kết quả tự kiểm tra (`python selftest.py --mau ..\workdir\mau\ext4`)

```text
Hệ thống: ext4
--info: cluster_size đúng; tập tin đúng 5/5
Tình huống 1: nội dung đúng 5/5, đúng cả tên/đường dẫn 5/5
Tình huống 2: nội dung đúng 3/3, đúng cả tên/đường dẫn 3/3
Tình huống 3: nội dung đúng 1/1, đúng cả tên/đường dẫn 1/1
```

### B. Tổng hợp `SHA256SUMS` các tập tin phục hồi từ tình huống mở rộng `ext_root.img`

| Tập tin | Inode (Offset) | Kích thước | SHA-256 (khớp 100% `clean.json`) |
| :--- | :---: | :---: | :--- |
| `DATA/F41.TXT` | `13` (`0x49c00`) | `185 B` | `1884848e9dbb5b45223f24faf110f68190f05fce117dabe622a812f05cb32b47` |
| `DATA/K03.PNG` | `14` (`0x49d00`) | `247 612 B` | `fbe4f6c7cdb01ce83e358a9511d687d43b8e187a55be9bffb2ee3d440ccf4b83` |
| `DATA/W04.JPG` | `15` (`0x49e00`) | `203 712 B` | `5861b67815868c16852b81e3e842d4541ddb29945f59bebaa2198f5f499e70fd` |
| `DATA/X24.PDF` | `16` (`0x49f00`) | `205 500 B` | `0183501cf65d4ec3463fc9e47ac1a6c7ea62a64e6620731044b20227e529cbd5` |
| `DATA/D79.JPG` | `17` (`0x4a000`) | `376 558 B` | `cc6f2a6d9759f73ea6ba4afcb0274ddf3d9377161f504d0425271856b1f8c652` |

### C. Bảng phân công công việc nhóm `DSO9642`

| MSSV | Họ và tên | Tệp / Mô-đun đảm nhiệm | Nội dung thực hiện | Mức độ hoàn thành |
| :---: | :--- | :--- | :--- | :---: |
| `23120256` | **Trần Đại Hiệp** | `ext4_core.py`, `ext4_helpers.py`, `phuc_hoi/case1.py`, `phuc_hoi/case2.py`, `bai_lam.py` (`info`, `case1`, `case2`) | Phân tích cấu trúc byte Ext4 trên HxD; cài đặt lõi giải mã Ext4 và lệnh `--info`; thuật toán kiểm toán & phục hồi Tình huống 1, Tình huống 2; viết Báo cáo Chương 1, 2, 3. | 100% |
| `23120253` | **Nguyễn Mạnh Hiền** | `jpeg_decoder.py`, `phuc_hoi/case3.py`, `phuc_hoi/case_ext.py`, `mo_rong.json`, `bai_lam.py` (`case3`, `case_ext`, `repair`, `corrupt`) | Xây dựng bộ phân tích header & giải mã Huffman Baseline JPEG thuần Python; thuật toán ghép mảnh Tình huống 3; cài đặt `--repair` (Case 1, 2, 3, `ext`) và tình huống mở rộng `ext-root` (`--corrupt`, `--case ext`); viết Báo cáo Chương 4, 5 & kiểm thử tổng thể. | 100% |
