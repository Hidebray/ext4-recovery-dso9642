"""PHẦN LÀM BÀI CỦA NHÓM DSO9642 — HỆ THỐNG TẬP TIN EXT4.

Quy tắc:
  * Tự giải mã mọi cấu trúc từ byte (dùng binio.AnhDia). Cấm thư viện phân tích hệ thống tập tin
    (pytsk3, dfvfs, pyfatfs, libntfs, libext2fs...) và cấm gọi công cụ ngoài (subprocess, os.system).
  * Không cố định offset / số cluster / giá trị của ảnh nhóm: chương trình sẽ chạy trên ảnh ẩn.
  * Không ghi lên ảnh đầu vào; muốn sửa thì img.sao_chep(...).
  * Ghi nhật ký mọi bước quan trọng: self.log.buoc(...), self.log.quyet_dinh(...).
  * Có thể tách mã ra nhiều tệp (vd. ext4_core.py) và import vào đây.
"""
from ext4_core import read_gdt, read_superblock
from ext4_helpers import parse_basic_params, walk_files
from phuc_hoi.case1 import recover_case1, repair_case1
from phuc_hoi.case2 import recover_case2, repair_case2
from phuc_hoi.case3 import recover_case3, repair_case3
from phuc_hoi.case_ext import corrupt_ext_root, recover_ext_root, repair_ext_root


class BaiLam:
    def __init__(self, log):
        self.log = log

    def info(self, img):
        """Đọc ảnh NGUYÊN VẸN, trả về fs, cluster_size và danh sách files."""
        sb = read_superblock(img)
        block_size, _, desc_size, group_count, gdt_offset = parse_basic_params(sb)
        gdt = read_gdt(img, gdt_offset, group_count, desc_size)
        found = walk_files(img, gdt, sb["s_inodes_per_group"], sb["s_inode_size"], block_size)
        files = [
            {"path": rel, "size": inode["i_size_lo"] | (inode["i_size_high"] << 32)}
            for rel, _, _, inode in found
        ]
        return {
            "fs": "ext4",
            "cluster_size": block_size,
            "files": files,
        }

    def case1(self, img, out):
        """Tình huống 1 — sai tham số superblock."""
        recover_case1(img, out, self.log)

    def case2(self, img, out):
        """Tình huống 2 — sai directory entry."""
        recover_case2(img, out, self.log)

    def case3(self, img, out):
        """Tình huống 3 — sai chuỗi vị trí (phân mảnh JPEG)."""
        recover_case3(img, out, self.log)

    def case_ext(self, img, out):
        """Tình huống mở rộng ext-root (Inode 2 bị ghi 0)."""
        recover_ext_root(img, out, self.log)

    def repair(self, img, case, anh_moi):
        """--repair: sửa trên bản sao và ghi ra anh_moi."""
        repair_handlers = {
            "1": repair_case1,
            "2": repair_case2,
            "3": repair_case3,
            "ext": repair_ext_root,
        }
        handler = repair_handlers.get(case)
        if handler is None:
            raise NotImplementedError(f"repair case={case}")

        ban_sua = img.sao_chep(anh_moi)
        try:
            handler(img, ban_sua, self.log)
            self.log.quyet_dinh("Hoàn tất sửa ảnh trên bản sao", case=case, anh_moi=anh_moi)
        finally:
            ban_sua.dong()

    def corrupt(self, img, dac_ta, anh_hong):
        """--corrupt: từ ảnh sạch, tạo ảnh hỏng theo đặc tả JSON của nhóm."""
        return corrupt_ext_root(img, dac_ta, anh_hong, self.log)
