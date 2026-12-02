"""Core Ext4 parser — các hàm đọc thuần túy theo cấu trúc byte trên slide."""
import struct

SUPERBLOCK_OFFSET = 0x400
EXT4_SUPER_MAGIC = 0xEF53
EXT4_EXTENT_MAGIC = 0xF30A
EXT4_ROOT_INO = 2

EXT4_INCOMPAT_64BIT = 0x0080
S_IFMT = 0xF000
S_IFDIR = 0x4000
S_IFREG = 0x8000

FT_REG_FILE = 1
FT_DIR = 2


def read_superblock(img, offset=SUPERBLOCK_OFFSET):
    s_magic = img.u16(offset + 0x38)
    if s_magic != EXT4_SUPER_MAGIC:
        raise ValueError(f"Not an Ext4 Superblock: {s_magic:#x}")

    s_rev_level = img.u32(offset + 0x4C)
    return {
        "s_inodes_count":         img.u32(offset + 0x00),
        "s_blocks_count_lo":      img.u32(offset + 0x04),
        "s_free_blocks_count_lo": img.u32(offset + 0x0C),
        "s_free_inodes_count":    img.u32(offset + 0x10),
        "s_first_data_block":     img.u32(offset + 0x14),
        "s_log_block_size":       img.u32(offset + 0x18),
        "s_blocks_per_group":     img.u32(offset + 0x20),
        "s_inodes_per_group":     img.u32(offset + 0x28),
        "s_wtime":                img.u32(offset + 0x30),
        "s_magic":                s_magic,
        "s_state":                img.u16(offset + 0x3A),
        "s_rev_level":            s_rev_level,
        "s_first_ino":            img.u32(offset + 0x54) if s_rev_level >= 1 else 11,
        "s_inode_size":           img.u16(offset + 0x58) if s_rev_level >= 1 else 128,
        "s_feature_compat":       img.u32(offset + 0x5C),
        "s_feature_incompat":     img.u32(offset + 0x60),
        "s_feature_ro_compat":    img.u32(offset + 0x64),
        "s_volume_name":          img.doc(offset + 0x78, 16).split(b"\x00", 1)[0].decode("ascii", "replace"),
        "s_journal_inum":         img.u32(offset + 0xE0),
        "s_desc_size":            img.u16(offset + 0xFE),
        "s_jnl_blocks":           img.doc(offset + 0x10C, 68),
        "s_blocks_count_hi":      img.u32(offset + 0x150),
    }


def read_gdt(img, gdt_offset, group_count, desc_size):
    gdt = []
    for g in range(group_count):
        off = gdt_offset + g * desc_size
        gd = {
            "bg_block_bitmap_lo":      img.u32(off + 0x00),
            "bg_inode_bitmap_lo":      img.u32(off + 0x04),
            "bg_inode_table_lo":       img.u32(off + 0x08),
            "bg_free_blocks_count_lo": img.u16(off + 0x0C),
            "bg_free_inodes_count_lo": img.u16(off + 0x0E),
            "bg_used_dirs_count_lo":   img.u16(off + 0x10),
            "bg_flags":                img.u16(off + 0x12),
            "bg_itable_unused_lo":     img.u16(off + 0x1C),
            "bg_checksum":             img.u16(off + 0x1E),
            "bg_block_bitmap_hi":      img.u32(off + 0x20) if desc_size >= 64 else 0,
            "bg_inode_bitmap_hi":      img.u32(off + 0x24) if desc_size >= 64 else 0,
            "bg_inode_table_hi":       img.u32(off + 0x28) if desc_size >= 64 else 0,
        }
        gdt.append(gd)
    return gdt


def read_inode(img, offset, inode_size):
    ext = inode_size >= 0x98
    return {
        "i_mode":        img.u16(offset + 0x00),
        "i_uid":         img.u16(offset + 0x02),
        "i_size_lo":     img.u32(offset + 0x04),
        "i_atime":       img.u32(offset + 0x08),
        "i_ctime":       img.u32(offset + 0x0C),
        "i_mtime":       img.u32(offset + 0x10),
        "i_dtime":       img.u32(offset + 0x14),
        "i_gid":         img.u16(offset + 0x18),
        "i_links_count": img.u16(offset + 0x1A),
        "i_blocks_lo":   img.u32(offset + 0x1C),
        "i_flags":       img.u32(offset + 0x20),
        "i_block":       img.doc(offset + 0x28, 60),
        "i_generation":   img.u32(offset + 0x64),
        "i_file_acl_lo":  img.u32(offset + 0x68),
        "i_size_high":    img.u32(offset + 0x6C),
        "i_blocks_high":  img.u16(offset + 0x74),
        "i_uid_high":     img.u16(offset + 0x78),
        "i_gid_high":     img.u16(offset + 0x7A),
        "i_checksum_lo":  img.u16(offset + 0x7C),
        "i_extra_isize":  img.u16(offset + 0x80) if ext else 0,
        "i_checksum_hi":  img.u16(offset + 0x82) if ext else 0,
        "i_ctime_extra":  img.u32(offset + 0x84) if ext else 0,
        "i_mtime_extra":  img.u32(offset + 0x88) if ext else 0,
        "i_atime_extra":  img.u32(offset + 0x8C) if ext else 0,
        "i_crtime":       img.u32(offset + 0x90) if ext else 0,
        "i_crtime_extra": img.u32(offset + 0x94) if ext else 0,
    }


def read_extents(i_block, img=None, block_size=None):
    eh_magic, eh_entries, eh_max, eh_depth, eh_generation = struct.unpack_from("<HHHHI", i_block, 0)
    entries = []
    if eh_magic == EXT4_EXTENT_MAGIC:
        for k in range(eh_entries):
            pos = 12 + k * 12
            if pos + 12 > len(i_block):
                break
            if eh_depth == 0:
                ee_block, ee_len, ee_start_hi, ee_start_lo = struct.unpack_from("<IHHI", i_block, pos)
                entries.append({
                    "ee_block":    ee_block,
                    "ee_len":      ee_len,
                    "ee_start_hi": ee_start_hi,
                    "ee_start_lo": ee_start_lo,
                })
            else:
                ei_block, ei_leaf_lo, ei_leaf_hi, ei_unused = struct.unpack_from("<IIHH", i_block, pos)
                if img is not None and block_size is not None:
                    leaf_blk = ei_leaf_lo | (ei_leaf_hi << 32)
                    child_buf = img.doc(leaf_blk * block_size, block_size)
                    entries.extend(read_extents(child_buf, img, block_size)["entries"])
                else:
                    entries.append({
                        "ei_block":   ei_block,
                        "ei_leaf_lo": ei_leaf_lo,
                        "ei_leaf_hi": ei_leaf_hi,
                        "ei_unused":  ei_unused,
                    })
    return {
        "eh_magic":      eh_magic,
        "eh_entries":    eh_entries,
        "eh_max":        eh_max,
        "eh_depth":      eh_depth,
        "eh_generation": eh_generation,
        "entries":       entries,
    }


def read_dir_entries(img, block_offset, block_size, include_zero=False):
    buf = img.doc(block_offset, block_size)
    entries = []
    pos = 0
    while pos + 8 <= block_size:
        inode, rec_len, name_len, file_type = struct.unpack_from("<IHBB", buf, pos)
        if rec_len < 8 or pos + rec_len > block_size:
            break
        if file_type == 0xDE:
            break
        if inode != 0 or (include_zero and name_len > 0):
            name = buf[pos + 8:pos + 8 + name_len].decode("ascii", "replace")
            entries.append({
                "offset":    block_offset + pos,
                "inode":     inode,
                "rec_len":   rec_len,
                "name_len":  name_len,
                "file_type": file_type,
                "name":      name,
            })
        pos += rec_len
    return entries


def read_file_data(img, inode, block_size):
    size = inode["i_size_lo"] | (inode["i_size_high"] << 32)
    if size == 0:
        return b""
    buf = bytearray(size)
    for leaf in read_extents(inode["i_block"], img, block_size)["entries"]:
        if leaf["ee_len"] > 32768 or leaf["ee_len"] == 0:
            continue
        dst = leaf["ee_block"] * block_size
        if dst >= size:
            continue
        read_len = min(leaf["ee_len"] * block_size, size - dst)
        src = (leaf["ee_start_lo"] | (leaf["ee_start_hi"] << 32)) * block_size
        buf[dst:dst + read_len] = img.doc(src, read_len)
    return bytes(buf)
