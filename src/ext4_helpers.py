from ext4_core import (
    EXT4_INCOMPAT_64BIT,
    EXT4_ROOT_INO,
    FT_DIR,
    FT_REG_FILE,
    S_IFDIR,
    S_IFMT,
    S_IFREG,
    read_dir_entries,
    read_extents,
    read_inode,
)


def parse_basic_params(sb):
    is_64bit = bool(sb["s_feature_incompat"] & EXT4_INCOMPAT_64BIT)
    block_size = 1024 << sb["s_log_block_size"]
    blocks_count = sb["s_blocks_count_lo"] | ((sb["s_blocks_count_hi"] << 32) if is_64bit else 0)
    desc_size = sb["s_desc_size"] if (is_64bit and sb["s_desc_size"] >= 32) else 32
    group_count = (blocks_count - sb["s_first_data_block"] + sb["s_blocks_per_group"] - 1) // sb["s_blocks_per_group"]
    gdt_offset = (sb["s_first_data_block"] + 1) * block_size
    return block_size, blocks_count, desc_size, group_count, gdt_offset


def inode_offset(gdt, ino, inodes_per_group, inode_size, block_size):
    g = (ino - 1) // inodes_per_group
    i = (ino - 1) % inodes_per_group
    it = gdt[g]["bg_inode_table_lo"] | (gdt[g]["bg_inode_table_hi"] << 32)
    return it * block_size + i * inode_size


def walk_files(img, gdt, inodes_per_group, inode_size, block_size, root_ino=EXT4_ROOT_INO):
    files = []
    visited = set()

    def walk(dir_ino, prefix):
        if dir_ino in visited:
            return
        visited.add(dir_ino)
        off = inode_offset(gdt, dir_ino, inodes_per_group, inode_size, block_size)
        inode = read_inode(img, off, inode_size)
        if (inode["i_mode"] & S_IFMT) != S_IFDIR:
            return

        for leaf in read_extents(inode["i_block"], img, block_size)["entries"]:
            ee_len = leaf["ee_len"] - 32768 if leaf["ee_len"] > 32768 else leaf["ee_len"]
            ee_start = leaf["ee_start_lo"] | (leaf["ee_start_hi"] << 32)
            for b in range(ee_len):
                block_offset = (ee_start + b) * block_size
                entries = read_dir_entries(img, block_offset, block_size)
                for ent in entries:
                    if ent["name"] in (".", ".."):
                        continue
                    rel = f"{prefix}/{ent['name']}" if prefix else ent["name"]
                    child_off = inode_offset(gdt, ent["inode"], inodes_per_group, inode_size, block_size)
                    child = read_inode(img, child_off, inode_size)
                    is_dir = ent["file_type"] == FT_DIR or (child["i_mode"] & S_IFMT) == S_IFDIR
                    is_reg = ent["file_type"] == FT_REG_FILE or (child["i_mode"] & S_IFMT) == S_IFREG
                    if is_dir:
                        walk(ent["inode"], rel)
                    elif is_reg:
                        files.append((rel, ent["inode"], child_off, child))

    walk(root_ino, "")
    return files


def detect_file_format(data):
    if len(data) >= 4 and data.startswith(b"\xff\xd8\xff") and b"\xff\xd9" in data[-16:]:
        return "JPG"
    if len(data) >= 16 and data.startswith(b"\x89PNG\r\n\x1a\n") and b"IEND\xaeB`\x82" in data[-16:]:
        return "PNG"
    if len(data) >= 10 and data.startswith(b"%PDF-") and b"%%EOF" in data[-64:]:
        return "PDF"
    if 0 < len(data) <= 4096 and b"\x00" not in data:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return None
        if all(ch in "\r\n\t" or ord(ch) >= 32 for ch in text):
            return "TXT"
    return None


def get_journal_blocks(img, sb, gdt, block_size):
    j_blocks = set()
    j_ino = sb["s_journal_inum"]
    if 1 <= j_ino <= sb["s_inodes_count"]:
        j_off = inode_offset(gdt, j_ino, sb["s_inodes_per_group"], sb["s_inode_size"], block_size)
        j_inode = read_inode(img, j_off, sb["s_inode_size"])
        for leaf in read_extents(j_inode["i_block"], img, block_size)["entries"]:
            st = leaf["ee_start_lo"] | (leaf["ee_start_hi"] << 32)
            ln = leaf["ee_len"] - 32768 if leaf["ee_len"] > 32768 else leaf["ee_len"]
            for b in range(st, st + ln):
                j_blocks.add(b)
    return j_blocks
