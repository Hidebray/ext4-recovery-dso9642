from ext4_core import (
    EXT4_ROOT_INO,
    FT_DIR,
    FT_REG_FILE,
    S_IFDIR,
    S_IFMT,
    S_IFREG,
    read_dir_entries,
    read_extents,
    read_file_data,
    read_gdt,
    read_inode,
    read_superblock,
)
from ext4_helpers import detect_file_format, inode_offset, parse_basic_params


def match_orphan_inodes(img, sb, gdt, block_size):
    inodes_per_group = sb["s_inodes_per_group"]
    inode_size = sb["s_inode_size"]

    # Bước 1: Duyệt toàn bộ cây thư mục (bật include_zero=True để không bỏ sót entry bị xóa inode về 0)
    # -> gom tập inode đang có tên trỏ tới (referenced) và danh sách entry mất liên kết (broken_entries)
    referenced = set()
    broken_entries = []
    visited = set()

    def walk_all(dir_ino, prefix):
        if dir_ino in visited:
            return
        visited.add(dir_ino)
        referenced.add(dir_ino)

        off = inode_offset(gdt, dir_ino, inodes_per_group, inode_size, block_size)
        inode = read_inode(img, off, inode_size)
        if (inode["i_mode"] & S_IFMT) != S_IFDIR:
            return

        for leaf in read_extents(inode["i_block"], img, block_size)["entries"]:
            ee_len = leaf["ee_len"] - 32768 if leaf["ee_len"] > 32768 else leaf["ee_len"]
            ee_start = leaf["ee_start_lo"] | (leaf["ee_start_hi"] << 32)
            for b in range(ee_len):
                # include_zero=True để vẫn đọc được các Directory Entry bị sửa inode = 0
                entries = read_dir_entries(img, (ee_start + b) * block_size, block_size, include_zero=True)
                for ent in entries:
                    if ent["inode"] != 0:
                        referenced.add(ent["inode"])
                    if ent["name"] in (".", ".."):
                        continue
                    rel = f"{prefix}/{ent['name']}" if prefix else ent["name"]

                    # Entry bị phá liên kết (inode == 0) -> lấy phần mở rộng để đối chiếu ở Bước 3
                    if ent["inode"] == 0:
                        if ent["file_type"] == FT_REG_FILE or "." in ent["name"]:
                            ext_name = ent["name"].rsplit(".", 1)[-1].upper() if "." in ent["name"] else ""
                            if ext_name == "JPEG":
                                ext_name = "JPG"
                            broken_entries.append((rel, ent["offset"], ext_name))
                        continue

                    # Nếu là thư mục con hợp lệ thì tiếp tục đệ quy xuống dưới
                    child_off = inode_offset(gdt, ent["inode"], inodes_per_group, inode_size, block_size)
                    child = read_inode(img, child_off, inode_size)
                    if ent["file_type"] == FT_DIR or (child["i_mode"] & S_IFMT) == S_IFDIR:
                        walk_all(ent["inode"], rel)

    walk_all(EXT4_ROOT_INO, "")

    # Bước 2: Quét Inode Bitmap của tất cả Block Group để tìm các Inode mồ côi
    # (đang được đánh dấu bit=1 trên bitmap nhưng không có Directory Entry nào trỏ tới)
    all_orphans = []
    valid_orphans = []
    for g, gd in enumerate(gdt):
        ib_blk = gd["bg_inode_bitmap_lo"] | (gd["bg_inode_bitmap_hi"] << 32)
        bmp = img.doc(ib_blk * block_size, block_size)
        base_ino = g * inodes_per_group
        limit = min(inodes_per_group, sb["s_inodes_count"] - base_ino)

        for byte_idx in range((limit + 7) // 8):
            b = bmp[byte_idx]
            if b == 0:
                continue  # Cả 8 inode trong byte này đều trống -> bỏ qua nhanh
            for bit in range(8):
                if not (b & (1 << bit)):
                    continue
                local = byte_idx * 8 + bit
                if local >= limit:
                    continue
                ino = base_ino + local + 1  # Inode đánh số từ 1
                # Bỏ qua inode hệ thống (1..s_first_ino-1) và các inode đã có tên trong cây thư mục
                if ino < sb["s_first_ino"] or ino in referenced:
                    continue

                off = inode_offset(gdt, ino, inodes_per_group, inode_size, block_size)
                inode = read_inode(img, off, inode_size)
                # Chỉ lấy tập tin thường (S_IFREG) chưa bị xóa thật (links > 0 và dtime == 0)
                if (inode["i_mode"] & S_IFMT) != S_IFREG:
                    continue
                if inode["i_links_count"] == 0 or inode["i_dtime"] != 0:
                    continue

                # Đọc nội dung file và nhận diện định dạng thật từ magic bytes đầu/cuối
                data = read_file_data(img, inode, block_size)
                fmt = detect_file_format(data)
                all_orphans.append((ino, off, fmt, len(data), data[:8].hex().upper()))
                if fmt is not None:
                    valid_orphans.append((ino, off, fmt, data))

    # Bước 3: Ghép từng entry mất liên kết với inode mồ côi khớp định dạng (phần mở rộng == magic bytes)
    matched = []
    used_inos = set()
    for rel, ent_off, ext_name in broken_entries:
        cands = [o for o in valid_orphans if o[2] == ext_name and o[0] not in used_inos]
        if not cands:
            continue
        ino, ino_off, fmt, data = cands[0]
        used_inos.add(ino)
        matched.append((rel, ent_off, ino, ino_off, fmt, data))

    return broken_entries, all_orphans, matched


def recover_case2(img, out, log):
    sb = read_superblock(img)
    block_size, _, desc_size, group_count, gdt_offset = parse_basic_params(sb)
    gdt = read_gdt(img, gdt_offset, group_count, desc_size)
    broken_entries, all_orphans, matched = match_orphan_inodes(img, sb, gdt, block_size)

    for rel, ent_off, ext_name in broken_entries:
        log.buoc(f"Phát hiện entry mất liên kết (inode=0): {rel}", offset=ent_off, gia_tri=f"duoi={ext_name}")
    for ino, off, fmt, size, magic in all_orphans:
        log.buoc(f"Phát hiện inode mồ côi {ino}", offset=off, gia_tri=f"size={size}, dinh_dang={fmt or 'LOAI_BO'}, magic={magic}")

    for rel, ent_off, ino, ino_off, fmt, data in matched:
        out.luu(rel, data)
        log.quyet_dinh(
            f"Ghép & trích xuất {rel} -> Inode {ino} (khớp {fmt})",
            dirent_offset=f"{ent_off:#x}",
            inode_offset=f"{ino_off:#x}",
            size=len(data),
        )
    log.quyet_dinh("Hoàn tất phục hồi Tình huống 2", so_tap_tin=len(matched))


def repair_case2(img, ban_sua, log):
    sb = read_superblock(img)
    block_size, _, desc_size, group_count, gdt_offset = parse_basic_params(sb)
    gdt = read_gdt(img, gdt_offset, group_count, desc_size)
    _, _, matched = match_orphan_inodes(img, sb, gdt, block_size)

    # Ghi khôi phục lại số inode (4 byte đầu của mỗi Directory Entry bị xóa về 0) trên bản sao
    for rel, ent_off, ino, _, _, _ in matched:
        ban_sua.ghi_u32(ent_off, ino)
        log.buoc(f"Sửa inode directory entry {rel}", offset=ent_off, gia_tri=f"0 -> {ino}")
