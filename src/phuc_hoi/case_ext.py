import struct
from ext4_core import (
    EXT4_EXTENT_MAGIC,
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
from ext4_helpers import get_journal_blocks, inode_offset, parse_basic_params, walk_files


def find_root_dir_block(img, sb, gdt, block_size):
    inodes_per_group = sb["s_inodes_per_group"]
    inode_size = sb["s_inode_size"]

    # Bước 1: Thu thập toàn bộ block của Ext4 Journal (Inode 8) để loại trừ
    # (vì Journal có thể lưu bản sao cũ của Root Directory Block -> dễ nhận nhầm)
    j_blocks = get_journal_blocks(img, sb, gdt, block_size)

    # Bước 2: Quét toàn đĩa theo bước nhảy block_size tìm mẫu đầu Directory Entry "." của thư mục gốc:
    # inode=2 (02 00 00 00) | rec_len=12 (0c 00) | name_len=1 (01)
    mau = b"\x02\x00\x00\x00\x0c\x00\x01"
    candidates = []
    pos = block_size
    while pos < img.kich_thuoc:
        off = img.tim(mau, bat_dau=pos, buoc=block_size)
        if off < 0:
            break
        blk_no = off // block_size
        pos = off + block_size
        if blk_no in j_blocks:
            continue

        # Kiểm chứng tầng 1: 2 entry đầu tiên bắt buộc là "." (inode=2) và ".." (inode=2)
        entries = read_dir_entries(img, off, block_size)
        if len(entries) < 2:
            continue
        e0, e1 = entries[0], entries[1]
        if not (e0["inode"] == EXT4_ROOT_INO and e0["name"] == "." and e1["inode"] == EXT4_ROOT_INO and e1["name"] == ".."):
            continue

        # Bước 3: Kiểm chứng chéo 2 chiều — đọc thư mục con bên trong ứng viên (như DATA, lost+found),
        # xác nhận entry ".." của thư mục con đó thực sự trỏ ngược về Inode 2
        valid_children = 0
        for ent in entries[2:]:
            if not (1 <= ent["inode"] <= sb["s_inodes_count"]):
                continue
            c_off = inode_offset(gdt, ent["inode"], inodes_per_group, inode_size, block_size)
            child = read_inode(img, c_off, inode_size)
            if (child["i_mode"] & S_IFMT) == S_IFDIR:
                c_exts = read_extents(child["i_block"], img, block_size)["entries"]
                if c_exts:
                    c_blk = c_exts[0]["ee_start_lo"] | (c_exts[0]["ee_start_hi"] << 32)
                    c_ents = read_dir_entries(img, c_blk * block_size, block_size)
                    if len(c_ents) >= 2 and c_ents[1]["name"] == ".." and c_ents[1]["inode"] == EXT4_ROOT_INO:
                        valid_children += 1
        if valid_children > 0:
            candidates.append((valid_children, blk_no, off, entries))

    if not candidates:
        raise ValueError("Không tìm thấy Root Directory Block trên ảnh đĩa")
    # Ưu tiên ứng viên có nhiều thư mục con xác thực ngược nhất (hòa thì lấy block nhỏ hơn)
    candidates.sort(key=lambda x: (-x[0], x[1]))
    valid_children, blk_no, off, entries = candidates[0]
    return blk_no, off, entries, valid_children


def recover_ext_root(img, out, log):
    sb = read_superblock(img)
    block_size, _, desc_size, group_count, gdt_offset = parse_basic_params(sb)
    gdt = read_gdt(img, gdt_offset, group_count, desc_size)
    inodes_per_group = sb["s_inodes_per_group"]
    inode_size = sb["s_inode_size"]

    # Ghi nhận trạng thái Inode 2 (thư mục gốc '/') đang bị ghi 0
    ino2_off = inode_offset(gdt, EXT4_ROOT_INO, inodes_per_group, inode_size, block_size)
    ino2 = read_inode(img, ino2_off, inode_size)
    log.buoc(
        "Phát hiện Inode 2 (thư mục gốc '/') bị xóa trắng",
        offset=ino2_off,
        gia_tri=f"i_mode={ino2['i_mode']:#x}, i_size={ino2['i_size_lo']}",
    )

    # Định vị Root Directory Block rồi duyệt thẳng từ các thư mục con (như DATA) để trích xuất mọi tập tin
    blk_no, root_off, root_entries, valid_children = find_root_dir_block(img, sb, gdt, block_size)
    log.quyet_dinh(
        "Tìm thấy Root Directory Block qua chữ ký '.'/'..' và kiểm chứng chéo thư mục con",
        root_block=blk_no,
        offset=f"{root_off:#x}",
        thu_muc_con_hop_le=valid_children,
        entries=[e["name"] for e in root_entries],
    )

    count = 0
    for ent in root_entries:
        if ent["name"] in (".", ".."):
            continue
        c_off = inode_offset(gdt, ent["inode"], inodes_per_group, inode_size, block_size)
        child = read_inode(img, c_off, inode_size)
        if ent["file_type"] == FT_DIR or (child["i_mode"] & S_IFMT) == S_IFDIR:
            sub_files = walk_files(img, gdt, inodes_per_group, inode_size, block_size, root_ino=ent["inode"])
            for sub_rel, ino, off, inode in sub_files:
                rel = f"{ent['name']}/{sub_rel}"
                data = read_file_data(img, inode, block_size)
                log.buoc(f"Trích xuất {rel}", offset=off, gia_tri=f"inode={ino}, size={len(data)}")
                out.luu(rel, data)
                count += 1
        elif ent["file_type"] == FT_REG_FILE or (child["i_mode"] & S_IFMT) == S_IFREG:
            data = read_file_data(img, child, block_size)
            log.buoc(f"Trích xuất {ent['name']}", offset=c_off, gia_tri=f"inode={ent['inode']}, size={len(data)}")
            out.luu(ent["name"], data)
            count += 1

    log.quyet_dinh("Hoàn tất phục hồi Tình huống mở rộng ext-root", so_tap_tin=count)


def repair_ext_root(img, ban_sua, log):
    sb = read_superblock(img)
    block_size, _, desc_size, group_count, gdt_offset = parse_basic_params(sb)
    gdt = read_gdt(img, gdt_offset, group_count, desc_size)
    root_blk, _, root_entries, _ = find_root_dir_block(img, sb, gdt, block_size)
    ino2_off = inode_offset(gdt, EXT4_ROOT_INO, sb["s_inodes_per_group"], sb["s_inode_size"], block_size)
    subdirs = sum(1 for e in root_entries if e["name"] not in (".", "..") and e["file_type"] == FT_DIR)

    # Tái tạo toàn bộ 256 byte cấu trúc Inode 2 chuẩn Ext4 trên bản sao
    ban_sua.ghi(ino2_off, b"\x00" * sb["s_inode_size"])
    ban_sua.ghi_u16(ino2_off + 0x00, 0x41ED)              # i_mode: S_IFDIR | 0755 (drwxr-xr-x)
    ban_sua.ghi_u32(ino2_off + 0x04, block_size)          # i_size_lo: 1 block (4096 B)
    ban_sua.ghi_u16(ino2_off + 0x1A, 2 + subdirs)         # i_links_count: '.' + '..' + mỗi thư mục con
    ban_sua.ghi_u32(ino2_off + 0x1C, block_size // 512)   # i_blocks_lo: số sector 512 B (8)
    ban_sua.ghi_u32(ino2_off + 0x20, 0x00080000)          # i_flags: EXT4_EXTENTS_FL (dùng Extent Tree)
    # Extent Header (eh_magic=0xF30A, entries=1, max=4, depth=0) + 1 Leaf trỏ về root_blk
    ban_sua.ghi(ino2_off + 0x28, struct.pack("<HHHHI", EXT4_EXTENT_MAGIC, 1, 4, 0, 0))
    ban_sua.ghi(ino2_off + 0x34, struct.pack("<IHHI", 0, 1, root_blk >> 32, root_blk & 0xFFFFFFFF))
    if sb["s_inode_size"] >= 0x82:
        ban_sua.ghi_u16(ino2_off + 0x80, 32)              # i_extra_isize = 32 B (chuẩn inode 256 B)

    log.buoc("Tái tạo Inode 2 trỏ về Root Directory Block", offset=ino2_off, gia_tri=f"root_blk={root_blk}, links={2 + subdirs}")


def corrupt_ext_root(img, dac_ta, anh_hong, log):
    sb = read_superblock(img)
    block_size, _, desc_size, group_count, gdt_offset = parse_basic_params(sb)
    gdt = read_gdt(img, gdt_offset, group_count, desc_size)
    inode_size = sb["s_inode_size"]
    target_ino = dac_ta.get("doi_tuong", {}).get("inode", EXT4_ROOT_INO)
    ino_off = inode_offset(gdt, target_ino, sb["s_inodes_per_group"], inode_size, block_size)

    # Tạo bản sao ảnh sạch rồi ghi 0 toàn bộ 256 byte của Inode 2 (tạo tình huống ext-root)
    ban_hong = img.sao_chep(anh_hong)
    try:
        ban_hong.ghi(ino_off, b"\x00" * inode_size)
    finally:
        ban_hong.dong()

    log.buoc(
        f"Ghi 0 toàn bộ Inode {target_ino} theo đặc tả {dac_ta.get('tinh_huong', 'ext-root')}",
        offset=ino_off,
        gia_tri=f"length={inode_size}",
    )
    return [{
        "offset": ino_off,
        "length": inode_size,
        "cau_truc": f"Inode {target_ino} (thư mục gốc '/') trong Bảng Inode BG 0",
    }]
