import struct
from ext4_core import SUPERBLOCK_OFFSET, read_extents, read_gdt, read_superblock
from ext4_helpers import parse_basic_params, walk_files
from jpeg_decoder import parse_jpeg_header, validate_jpeg


def has_invalid_jpeg_marker(blk, start_idx=0, allow_rst=False):
    # Trong luồng entropy nén Huffman của JPEG, mọi byte 0xFF dữ liệu đều phải kèm byte đệm 0x00 (byte-stuffing).
    # Nếu xuất hiện cặp FF xx (xx != 00, FF và không phải RST0..RST7) -> đây KHÔNG phải dữ liệu entropy JPEG hợp lệ.
    n = len(blk)
    for j in range(start_idx, n - 1):
        if blk[j] == 0xFF:
            nxt = blk[j + 1]
            if nxt == 0x00 or nxt == 0xFF:
                continue
            if allow_rst and 0xD0 <= nxt <= 0xD7:
                continue
            return True
    return False


def reassemble_jpeg_fragments(img, sb, gdt, block_size, max_gap=64):
    inodes_per_group = sb["s_inodes_per_group"]
    inode_size = sb["s_inode_size"]

    # Bước 1: Duyệt toàn bộ tập tin -> tìm file mục tiêu bị cắt thiếu extent (số block đang trỏ < số block cần)
    # và gom tập block đang thuộc về các file hợp lệ khác (occupied) để tránh đọc lấn sang
    found = walk_files(img, gdt, inodes_per_group, inode_size, block_size)
    target = None
    occupied = set()
    for rel, ino, off, inode in found:
        size = inode["i_size_lo"] | (inode["i_size_high"] << 32)
        exts = read_extents(inode["i_block"], img, block_size)["entries"]
        need = (size + block_size - 1) // block_size
        have = sum(e["ee_len"] for e in exts if e["ee_len"] <= 32768)
        if have < need and target is None:
            target = (rel, ino, off, size, need, exts)
        else:
            for e in exts:
                st = e["ee_start_lo"] | (e["ee_start_hi"] << 32)
                for b in range(st, st + e["ee_len"]):
                    occupied.add(b)

    if target is None:
        raise ValueError("Không tìm thấy tập tin bị cắt chuỗi extent ở Tình huống 3")

    rel, ino, ino_off, size, need, exts = target
    start_blk = exts[0]["ee_start_lo"] | (exts[0]["ee_start_hi"] << 32)

    # Bước 2: Phân tích header JPEG ở block đầu tiên và dò chặn trên độ dài mảnh 1 (len1_max)
    # Quét xuôi từng block từ start_blk: dừng ngay khi đụng block của file khác hoặc gặp marker FF xx bất hợp lệ
    blk0 = img.doc(start_blk * block_size, block_size)
    hdr = parse_jpeg_header(blk0)
    sos_off = hdr["entropy_offset"]
    allow_rst = hdr["restart_interval"] > 0

    len1_max = need - 1
    prev_ff = False
    for k in range(need):
        cur_blk = start_blk + k
        if k > 0 and cur_blk in occupied:
            len1_max = k
            break
        blk = blk0 if k == 0 else img.doc(cur_blk * block_size, block_size)
        # Kiểm tra cả trường hợp byte cuối block trước là 0xFF nối với byte đầu block hiện tại
        bad_join = prev_ff and blk[0] not in (0x00, 0xFF) and not (allow_rst and 0xD0 <= blk[0] <= 0xD7)
        if bad_join or has_invalid_jpeg_marker(blk, sos_off if k == 0 else 0, allow_rst):
            len1_max = k
            break
        prev_ff = (blk[block_size - 1] == 0xFF)

    # Bước 3: Tìm ứng viên block kết thúc (end_blk) chứa dấu kết thúc ảnh JPEG (EOI = FF D9)
    # Vì mảnh 1 + mảnh 2 dài đúng 'need' block, nếu khoảng trống giữa 2 mảnh là 'gap' block
    # thì block cuối cùng của ảnh PHẢI nằm ở: end_blk = start_blk + need - 1 + gap,
    # và 2 byte FF D9 PHẢI nằm đúng tại vị trí phần dư: tail_off = (size - 2) % block_size
    tail_off = (size - 2) % block_size
    eoi_candidates = []
    for gap in range(1, max_gap + 1):
        end_blk = start_blk + need - 1 + gap
        if end_blk in occupied:
            continue
        if (end_blk + 1) * block_size > img.kich_thuoc:
            break
        # Xử lý cả trường hợp hiếm 0xFF nằm ở byte cuối block trước và 0xD9 ở byte đầu end_blk
        if tail_off == block_size - 1:
            pair = img.doc((end_blk - 1) * block_size + block_size - 1, 2)
        else:
            pair = img.doc(end_blk * block_size + tail_off, 2)
        if pair == b"\xff\xd9":
            eoi_candidates.append((gap, end_blk))

    if not eoi_candidates:
        raise ValueError("Không tìm thấy block chứa dấu kết thúc FF D9 trong phạm vi 64 block")

    # Bước 4: Với mỗi ứng viên (gap, end_blk), dò ngược tìm chặn trên độ dài mảnh 2 (len2_max)
    # để thu hẹp khoảng điểm cắt [lo..hi], rồi giải mã toàn bộ luồng Huffman JPEG xác thực 100%
    for gap, end_blk in eoi_candidates:
        len2_max = 1
        for d in range(1, need):
            prev_blk_no = end_blk - d
            if prev_blk_no in occupied:
                break
            blk = img.doc(prev_blk_no * block_size, block_size)
            if has_invalid_jpeg_marker(blk, 0, allow_rst):
                break
            len2_max = d + 1

        lo = max(1, need - len2_max - 1)
        hi = min(len1_max, need - 1)
        for len1 in range(hi, lo - 1, -1):
            len2 = need - len1
            start2 = start_blk + len1 + gap
            if any((start2 + j) in occupied for j in range(len2)):
                continue
            raw = img.doc(start_blk * block_size, len1 * block_size) + img.doc(start2 * block_size, len2 * block_size)
            data = raw[:size]
            ok, info = validate_jpeg(data)
            if ok:
                return {
                    "path": rel,
                    "ino": ino,
                    "ino_off": ino_off,
                    "size": size,
                    "need": need,
                    "start_blk": start_blk,
                    "len1_max": len1_max,
                    "end_blk": end_blk,
                    "tail_off": tail_off,
                    "gap": gap,
                    "fragments": [(start_blk, len1), (start2, len2)],
                    "data": data,
                    "info": info,
                }

    raise ValueError("Không có cặp mảnh nào giải mã JPEG hợp lệ")


def recover_case3(img, out, log):
    sb = read_superblock(img)
    block_size, _, desc_size, group_count, gdt_offset = parse_basic_params(sb)
    gdt = read_gdt(img, gdt_offset, group_count, desc_size)
    kq = reassemble_jpeg_fragments(img, sb, gdt, block_size)

    log.buoc(
        f"Phát hiện tập tin thiếu extent: {kq['path']}",
        offset=kq["ino_off"],
        gia_tri=f"inode={kq['ino']}, i_size={kq['size']}, can={kq['need']} block, ee_start={kq['start_blk']}",
    )
    log.buoc(
        "Chặn trên mảnh 1 qua kiểm tra byte-stuffing JPEG",
        offset=(kq["start_blk"] + kq["len1_max"]) * block_size,
        gia_tri=f"len1_max={kq['len1_max']} (block loi dau tien={kq['start_blk'] + kq['len1_max']})",
    )
    log.buoc(
        "Tìm thấy block kết thúc chứa FF D9 khớp phần dư kích thước",
        offset=kq["end_blk"] * block_size + kq["tail_off"],
        gia_tri=f"gap={kq['gap']}, end_blk={kq['end_blk']}, tail_off={kq['tail_off']}",
    )

    out.luu(kq["path"], kq["data"])
    info = kq["info"]
    log.quyet_dinh(
        f"Ghép mảnh, giải mã JPEG & trích xuất {kq['path']}",
        fragments=[list(f) for f in kq["fragments"]],
        gap_blocks=kq["gap"],
        kich_thuoc_anh=f"{info['width']}x{info['height']}",
        so_mcu=info["total_mcus"],
        size=kq["size"],
    )
    log.quyet_dinh("Hoàn tất phục hồi Tình huống 3", path=kq["path"], size=kq["size"])


def repair_case3(img, ban_sua, log):
    sb = read_superblock(img)
    block_size, _, desc_size, group_count, gdt_offset = parse_basic_params(sb)
    gdt = read_gdt(img, gdt_offset, group_count, desc_size)
    kq = reassemble_jpeg_fragments(img, sb, gdt, block_size)
    (s1, l1), (s2, l2) = kq["fragments"]
    ino_off = kq["ino_off"]
    ib_off = ino_off + 0x28

    # Ghi lại Extent Tree (eh_entries=2 + 2 leaf extent cho mảnh 1 và mảnh 2) và cập nhật i_blocks_lo (theo sector 512B)
    ban_sua.ghi_u16(ib_off + 2, 2)
    ban_sua.ghi(ib_off + 12, struct.pack("<IHHI", 0, l1, s1 >> 32, s1 & 0xFFFFFFFF))
    ban_sua.ghi(ib_off + 24, struct.pack("<IHHI", l1, l2, s2 >> 32, s2 & 0xFFFFFFFF))
    ban_sua.ghi_u32(ino_off + 0x1C, (l1 + l2) * (block_size // 512))

    # Bật lại bit=1 trong Block Bitmap cho toàn bộ các block vừa khôi phục thuộc 2 mảnh
    first_data = sb["s_first_data_block"]
    bpg = sb["s_blocks_per_group"]
    group_added = {}
    total_added = 0
    for start_b, length_b in kq["fragments"]:
        for blk in range(start_b, start_b + length_b):
            g = (blk - first_data) // bpg
            k = (blk - first_data) % bpg
            bb_blk = gdt[g]["bg_block_bitmap_lo"] | (gdt[g]["bg_block_bitmap_hi"] << 32)
            byte_off = bb_blk * block_size + (k >> 3)
            cur = ban_sua.u8(byte_off)
            mask = 1 << (k & 7)
            if not (cur & mask):
                ban_sua.ghi_u8(byte_off, cur | mask)
                group_added[g] = group_added.get(g, 0) + 1
                total_added += 1

    # Giảm bộ đếm block trống tương ứng trong GDT và Superblock để filesystem nhất quán
    for g, added in group_added.items():
        gd_off = gdt_offset + g * desc_size
        old_free = ban_sua.u16(gd_off + 0x0C)
        if old_free >= added:
            ban_sua.ghi_u16(gd_off + 0x0C, old_free - added)
    if total_added > 0 and sb["s_free_blocks_count_lo"] >= total_added:
        ban_sua.ghi_u32(SUPERBLOCK_OFFSET + 0x0C, sb["s_free_blocks_count_lo"] - total_added)

    log.buoc(
        "Sửa 2 extent & bật lại block bitmap cho Case 3",
        offset=ino_off,
        gia_tri=f"fragments={kq['fragments']}, bit_khoi_phuc={total_added}",
    )
