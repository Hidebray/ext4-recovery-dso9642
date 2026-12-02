from ext4_core import (
    EXT4_INCOMPAT_64BIT,
    EXT4_ROOT_INO,
    EXT4_SUPER_MAGIC,
    S_IFDIR,
    S_IFMT,
    SUPERBLOCK_OFFSET,
    read_dir_entries,
    read_extents,
    read_file_data,
    read_gdt,
    read_inode,
    read_superblock,
)
from ext4_helpers import parse_basic_params, walk_files


def _can_open_root_dir(img, gd0, block_size, inode_size):
    # inode_size hợp lệ phải >= 128 và là lũy thừa của 2 (128, 256, 512...)
    if inode_size < 128 or (inode_size & (inode_size - 1)) != 0:
        return False

    # Từ đầu bảng Inode BG 0 (Inode 1), cộng thêm 1 * inode_size để sang Inode 2 (thư mục gốc '/')
    it0 = gd0["bg_inode_table_lo"] | (gd0["bg_inode_table_hi"] << 32)
    ino2_off = it0 * block_size + inode_size
    if ino2_off + inode_size > img.kich_thuoc:
        return False

    # Kiểm tra Inode 2 phải là thư mục (S_IFDIR) và có cây Extent hợp lệ (eh_magic == 0xF30A)
    ino2 = read_inode(img, ino2_off, inode_size)
    if (ino2["i_mode"] & S_IFMT) != S_IFDIR:
        return False
    leaves = read_extents(ino2["i_block"], img, block_size)["entries"]
    if not leaves:
        return False

    # Đọc block dữ liệu của thư mục gốc: 2 entry đầu bắt buộc là '.' và '..' cùng trỏ về Inode 2
    root_blk = leaves[0]["ee_start_lo"] | (leaves[0]["ee_start_hi"] << 32)
    if root_blk == 0 or (root_blk + 1) * block_size > img.kich_thuoc:
        return False
    ents = read_dir_entries(img, root_blk * block_size, block_size)
    return (
        len(ents) >= 2
        and ents[0]["inode"] == EXT4_ROOT_INO and ents[0]["name"] == "."
        and ents[1]["inode"] == EXT4_ROOT_INO and ents[1]["name"] == ".."
    )


def _is_gdt1_valid(img, gdt_offset, desc_size, total_blks):
    # Đọc GDT[0] và GDT[1] với bước nhảy desc_size (32 hoặc 64) để kiểm tra GDT[1] có hợp lệ không
    if desc_size not in (32, 64) or gdt_offset + 2 * desc_size > img.kich_thuoc:
        return False
    gdt2 = read_gdt(img, gdt_offset, 2, desc_size)
    it0 = gdt2[0]["bg_inode_table_lo"] | (gdt2[0]["bg_inode_table_hi"] << 32)
    bb1 = gdt2[1]["bg_block_bitmap_lo"] | (gdt2[1]["bg_block_bitmap_hi"] << 32)
    ib1 = gdt2[1]["bg_inode_bitmap_lo"] | (gdt2[1]["bg_inode_bitmap_hi"] << 32)
    it1 = gdt2[1]["bg_inode_table_lo"] | (gdt2[1]["bg_inode_table_hi"] << 32)
    # Nếu desc_size sai (vd 32 trên đĩa 64B), GDT[1] sẽ đọc nhầm nửa sau của GDT[0] (bằng 0)
    return 0 < bb1 < total_blks and 0 < ib1 < total_blks and 0 < it1 < total_blks and it1 != it0


def check_superblock(img, sb):
    is_64bit = bool(sb["s_feature_incompat"] & EXT4_INCOMPAT_64BIT)

    # Bước 1: Tìm đồng thời s_log_block_size và s_inode_size thật
    # Ưu tiên thử giá trị đang có trong sb trước, rồi mới thử lần lượt các mức chuẩn
    true_log_bs = None
    true_inode_size = None
    for log_bs in (sb["s_log_block_size"], 2, 1, 0):
        if log_bs not in (0, 1, 2):
            continue
        bs = 1024 << log_bs
        total_blks = img.kich_thuoc // bs
        gdt_off = 2048 if bs == 1024 else bs  # bs=1024 thì GDT ở block 2 (0x800), ngược lại ở block 1
        if gdt_off + 32 > img.kich_thuoc:
            continue
        # Đọc 32 byte đầu của GDT[0] (bố cục 32B đầu giống nhau ở cả chế độ 32-bit và 64-bit)
        gd0 = read_gdt(img, gdt_off, 1, 32)[0]
        if not (0 < gd0["bg_block_bitmap_lo"] < total_blks and 0 < gd0["bg_inode_bitmap_lo"] < total_blks and 0 < gd0["bg_inode_table_lo"] < total_blks):
            continue
        # Thử mở thư mục gốc '/' -> trúng cả block_size lẫn inode_size thì lưu lại luôn
        for isz in (sb["s_inode_size"], 256, 128, 512):
            if _can_open_root_dir(img, gd0, bs, isz):
                true_log_bs = log_bs
                true_inode_size = isz
                break
        if true_log_bs is not None:
            break
    if true_log_bs is None:
        raise ValueError("Không tìm được s_log_block_size và s_inode_size hợp lệ")
    block_size = 1024 << true_log_bs

    # Bước 2: Chốt s_first_data_block và gdt_offset từ block_size vừa tìm được
    true_first_data = 1 if block_size == 1024 else 0
    gdt_offset = (true_first_data + 1) * block_size

    # Bước 3: Chốt tổng số block thật của phân vùng từ kích thước file ảnh
    true_blocks_count = img.kich_thuoc // block_size

    # Bước 4: Kiểm tra s_desc_size (64 byte hay 32 byte) bằng cách đọc thử GDT[1]
    raw_desc = sb["s_desc_size"] if (is_64bit and sb["s_desc_size"] in (32, 64)) else 32
    other_desc = 32 if raw_desc == 64 else 64
    if _is_gdt1_valid(img, gdt_offset, raw_desc, true_blocks_count):
        true_desc_size = raw_desc
    elif _is_gdt1_valid(img, gdt_offset, other_desc, true_blocks_count):
        true_desc_size = other_desc
    else:
        true_desc_size = raw_desc

    # Bước 5: Quét Backup Superblock (magic 0xEF53 tại +0x38, khớp 16-byte UUID tại +0x68)
    # để suy ra s_blocks_per_group và tổng số Block Group (group_count)
    uuid = img.doc(SUPERBLOCK_OFFSET + 0x68, 16)
    has_uuid = any(uuid)
    backup_blocks = []
    pos = block_size  # Bỏ qua Block 0 (chứa Primary SB)
    while pos < img.kich_thuoc:
        found = img.tim(b"\x53\xef", bat_dau=pos)
        if found < 0:
            break
        sb_off = found - 0x38  # Lùi 0x38 byte về đầu cấu trúc Backup Superblock
        # Backup SB nằm ngay đầu Block Group (không có 0x400 boot padding) nên phải chia hết cho block_size
        if sb_off >= block_size and sb_off % block_size == 0 and sb_off + 0x78 <= img.kich_thuoc:
            khop = (img.doc(sb_off + 0x68, 16) == uuid) if has_uuid else (
                img.u32(sb_off + 0x00) == sb["s_inodes_count"]
                and img.u32(sb_off + 0x04) == sb["s_blocks_count_lo"]
            )
            if khop:
                backup_blocks.append((sb_off // block_size, sb_off))
        pos = found + 2

    if backup_blocks:
        # Theo SPARSE_SUPER, Backup SB đầu tiên luôn nằm ngay đầu BG 1 -> khoảng cách tới BG 0 là bpg
        true_bpg = backup_blocks[0][0] - true_first_data
        group_count = (true_blocks_count - true_first_data + true_bpg - 1) // true_bpg
    else:
        # Dự phòng khi không có Backup SB: đếm số dòng GDT liên tiếp có inode_table hợp lệ
        valid_groups = 0
        while gdt_offset + (valid_groups + 1) * true_desc_size <= img.kich_thuoc:
            gd = read_gdt(img, gdt_offset + valid_groups * true_desc_size, 1, true_desc_size)[0]
            it = gd["bg_inode_table_lo"] | (gd["bg_inode_table_hi"] << 32)
            if 0 < it < true_blocks_count:
                valid_groups += 1
            else:
                break
        group_count = max(valid_groups, 1)
        true_bpg = min(8 * block_size, (true_blocks_count - true_first_data + group_count - 1) // group_count)

    # Bước 6: Đọc đủ bảng GDT -> suy ra s_inodes_per_group & s_inodes_count
    gdt = read_gdt(img, gdt_offset, group_count, true_desc_size)
    stride_ipg = None
    bg1_free = None
    if group_count >= 2:
        it0 = gdt[0]["bg_inode_table_lo"] | (gdt[0]["bg_inode_table_hi"] << 32)
        it1 = gdt[1]["bg_inode_table_lo"] | (gdt[1]["bg_inode_table_hi"] << 32)
        # Khi FLEX_BG xếp các bảng inode liền kề trong BG 0, hiệu (it1 - it0) đổi ra đúng số inode/group
        if 0 < it0 < it1 < true_bpg:
            stride_ipg = (it1 - it0) * block_size // true_inode_size
        # Nếu BG 1 chưa có thư mục nào thì toàn bộ inode của nó đang trống -> free_inodes == inodes/group
        if gdt[1]["bg_used_dirs_count_lo"] == 0 and gdt[1]["bg_free_inodes_count_lo"] > 0:
            bg1_free = gdt[1]["bg_free_inodes_count_lo"]

    if stride_ipg is not None and bg1_free == stride_ipg:
        true_ipg = stride_ipg
    elif sb["s_inodes_count"] > 0 and sb["s_inodes_count"] % group_count == 0:
        true_ipg = sb["s_inodes_count"] // group_count
    elif bg1_free is not None:
        true_ipg = bg1_free
    elif stride_ipg is not None:
        true_ipg = stride_ipg
    else:
        true_ipg = sb["s_inodes_per_group"]
    true_inodes_count = true_ipg * group_count

    # Bước 7: So sánh toàn bộ các trường Nhóm 1 -> chỉ trả về danh sách trường sai + vị trí Backup SB
    bang_truong = [
        ("s_inodes_count",     0x00, 4, sb["s_inodes_count"],     true_inodes_count),
        ("s_blocks_count_lo",  0x04, 4, sb["s_blocks_count_lo"],  true_blocks_count & 0xFFFFFFFF),
        ("s_first_data_block", 0x14, 4, sb["s_first_data_block"], true_first_data),
        ("s_log_block_size",   0x18, 4, sb["s_log_block_size"],   true_log_bs),
        ("s_blocks_per_group", 0x20, 4, sb["s_blocks_per_group"], true_bpg),
        ("s_inodes_per_group", 0x28, 4, sb["s_inodes_per_group"], true_ipg),
        ("s_magic",            0x38, 2, sb["s_magic"],            EXT4_SUPER_MAGIC),
        ("s_inode_size",       0x58, 2, sb["s_inode_size"],       true_inode_size),
    ]
    if is_64bit:
        bang_truong.append(("s_desc_size", 0xFE, 2, sb["s_desc_size"], true_desc_size))

    truong_hong = [t for t in bang_truong if t[3] != t[4]]
    backup_offsets = [off for _, off in backup_blocks]
    return truong_hong, backup_offsets


def recover_case1(img, out, log):
    sb = read_superblock(img)
    truong_hong, backup_offsets = check_superblock(img, sb)

    # Cập nhật lại các trường bị sai ngay trên bản sao dict sb trong RAM; các trường còn lại giữ nguyên
    for ten, _, _, _, true_val in truong_hong:
        sb[ten] = true_val

    # Tận dụng lại parse_basic_params(sb) y hệt luồng --info bình thường
    block_size, _, desc_size, group_count, gdt_offset = parse_basic_params(sb)
    for sb_off in backup_offsets:
        log.buoc("Tìm thấy Backup Superblock khớp UUID", offset=sb_off, gia_tri=f"block={sb_off // block_size}")
    for ten, rel_off, _, raw_val, true_val in truong_hong:
        log.buoc(f"Phát hiện & khôi phục {ten}", offset=SUPERBLOCK_OFFSET + rel_off, gia_tri=f"{raw_val} -> {true_val}")
    log.quyet_dinh(
        "Chốt tham số Superblock sau kiểm toán",
        block_size=block_size,
        s_blocks_per_group=sb["s_blocks_per_group"],
        s_inodes_per_group=sb["s_inodes_per_group"],
        group_count=group_count,
    )

    gdt = read_gdt(img, gdt_offset, group_count, desc_size)
    found = walk_files(img, gdt, sb["s_inodes_per_group"], sb["s_inode_size"], block_size)
    for rel, ino, off, inode in found:
        data = read_file_data(img, inode, block_size)
        log.buoc(f"Trích xuất {rel}", offset=off, gia_tri=f"inode={ino}, size={len(data)}")
        out.luu(rel, data)
    log.quyet_dinh("Hoàn tất phục hồi Tình huống 1", so_tap_tin=len(found))


def repair_case1(img, ban_sua, log):
    sb = read_superblock(img)
    truong_hong, backup_offsets = check_superblock(img, sb)
    # Ghi sửa đúng các trường bị hỏng lên Primary SB (0x400) và toàn bộ Backup SB
    for sb_off in [SUPERBLOCK_OFFSET] + backup_offsets:
        for ten, rel_off, size_b, raw_val, true_val in truong_hong:
            if size_b == 4:
                ban_sua.ghi_u32(sb_off + rel_off, true_val)
            else:
                ban_sua.ghi_u16(sb_off + rel_off, true_val)
            log.buoc(f"Sửa {ten} trên bản sao", offset=sb_off + rel_off, gia_tri=f"{raw_val} -> {true_val}")
