"""Bộ kiểm tra cấu trúc và giải mã Baseline JPEG thuần Python (chỉ dùng thư viện chuẩn)."""
import struct


def _build_huffman_table(counts, symbols):
    fast = [None] * 256
    slow = {}
    code = 0
    idx = 0
    for bits in range(1, 17):
        for _ in range(counts[bits - 1]):
            sym = symbols[idx]
            idx += 1
            if bits <= 8:
                shift = 8 - bits
                base = code << shift
                for pad in range(1 << shift):
                    fast[base | pad] = (sym, bits)
            else:
                slow[(bits, code)] = sym
            code += 1
        code <<= 1
    return fast, slow


def parse_jpeg_header(data):
    if len(data) < 4 or data[0] != 0xFF or data[1] != 0xD8:
        raise ValueError("Thiếu chữ ký đầu JPEG (FF D8)")

    pos = 2
    n = len(data)
    sof = None
    huff = {}
    restart_interval = 0
    sos = None
    entropy_offset = None

    while pos + 2 <= n:
        while pos < n and data[pos] == 0xFF:
            pos += 1
        if pos >= n:
            break
        marker = data[pos]
        pos += 1

        if marker == 0xD9:
            break
        if marker == 0x00 or (0xD0 <= marker <= 0xD8) or marker == 0x01:
            continue
        if pos + 2 > n:
            raise ValueError("Header JPEG bị cắt cụt")
        seg_len = struct.unpack_from(">H", data, pos)[0]
        if seg_len < 2 or pos + seg_len > n:
            raise ValueError(f"Độ dài segment không hợp lệ tại marker FF {marker:02X}")
        seg = data[pos + 2:pos + seg_len]
        pos += seg_len

        if marker in (0xC0, 0xC1):
            precision, height, width, num_comps = struct.unpack_from(">BHHB", seg, 0)
            comps = {}
            max_h = 1
            max_v = 1
            for c in range(num_comps):
                cid, hv, qt = struct.unpack_from(">BBB", seg, 6 + c * 3)
                h_samp = hv >> 4
                v_samp = hv & 0x0F
                if h_samp == 0 or v_samp == 0:
                    raise ValueError("Hệ số sampling JPEG bằng 0")
                max_h = max(max_h, h_samp)
                max_v = max(max_v, v_samp)
                comps[cid] = (h_samp, v_samp, qt)
            sof = {
                "width": width,
                "height": height,
                "precision": precision,
                "max_h": max_h,
                "max_v": max_v,
                "comps": comps,
            }
        elif marker == 0xC4:
            p = 0
            while p < len(seg):
                tc_th = seg[p]
                tc = tc_th >> 4
                th = tc_th & 0x0F
                counts = seg[p + 1:p + 17]
                total_syms = sum(counts)
                syms = seg[p + 17:p + 17 + total_syms]
                if len(syms) != total_syms:
                    raise ValueError("Bảng DHT bị cắt cụt")
                huff[(tc, th)] = _build_huffman_table(counts, syms)
                p += 17 + total_syms
        elif marker == 0xDD:
            restart_interval = struct.unpack_from(">H", seg, 0)[0]
        elif marker == 0xDA:
            ns = seg[0]
            scan_comps = []
            for c in range(ns):
                cid, td_ta = struct.unpack_from(">BB", seg, 1 + c * 2)
                scan_comps.append((cid, td_ta >> 4, td_ta & 0x0F))
            sos = scan_comps
            entropy_offset = pos
            break

    if sof is None or sos is None or entropy_offset is None:
        raise ValueError("Thiếu SOF0 hoặc SOS trong header JPEG")

    return {
        "sof": sof,
        "huff": huff,
        "restart_interval": restart_interval,
        "sos": sos,
        "entropy_offset": entropy_offset,
    }


def validate_jpeg(data):
    if len(data) < 4 or data[:2] != b"\xff\xd8" or data[-2:] != b"\xff\xd9":
        return False, {"ly_do": "Sai chữ ký SOI/EOI"}

    try:
        hdr = parse_jpeg_header(data)
    except ValueError as e:
        return False, {"ly_do": str(e)}

    sof = hdr["sof"]
    huff = hdr["huff"]
    dri = hdr["restart_interval"]
    sos = hdr["sos"]
    start = hdr["entropy_offset"]
    end = len(data) - 2

    stream = bytearray()
    rst_positions = []
    i = start
    while i < end:
        b = data[i]
        if b != 0xFF:
            stream.append(b)
            i += 1
            continue
        if i + 1 >= end:
            return False, {"ly_do": "Gặp byte FF đơn lẻ cuối entropy"}
        nxt = data[i + 1]
        if nxt == 0x00:
            stream.append(0xFF)
            i += 2
        elif nxt == 0xFF:
            i += 1
        elif dri > 0 and 0xD0 <= nxt <= 0xD7:
            rst_positions.append((len(stream), nxt - 0xD0))
            i += 2
        else:
            return False, {"ly_do": f"Marker bất hợp lệ FF {nxt:02X} tại offset {i:#x}"}

    mcu_cols = (sof["width"] + 8 * sof["max_h"] - 1) // (8 * sof["max_h"])
    mcu_rows = (sof["height"] + 8 * sof["max_v"] - 1) // (8 * sof["max_v"])
    total_mcus = mcu_cols * mcu_rows

    plan = []
    for cid, td, ta in sos:
        if cid not in sof["comps"]:
            return False, {"ly_do": f"Thiếu thành phần {cid} trong SOF"}
        if (0, td) not in huff or (1, ta) not in huff:
            return False, {"ly_do": f"Thiếu bảng Huffman DC={td}/AC={ta}"}
        h_samp, v_samp, _ = sof["comps"][cid]
        dc_fast, dc_slow = huff[(0, td)]
        ac_fast, ac_slow = huff[(1, ta)]
        plan.append((h_samp * v_samp, dc_fast, dc_slow, ac_fast, ac_slow))

    buf = bytes(stream)
    blen = len(buf)
    bpos = 0
    bitbuf = 0
    nbits = 0
    rst_idx = 0

    for mcu in range(total_mcus):
        if dri > 0 and mcu > 0 and mcu % dri == 0:
            rem = nbits % 8
            if rem:
                pad = (bitbuf >> (nbits - rem)) & ((1 << rem) - 1)
                if pad != (1 << rem) - 1:
                    return False, {"ly_do": "Padding trước RST không hợp lệ"}
                nbits -= rem
            cur_byte = bpos - (nbits // 8)
            if rst_idx >= len(rst_positions) or rst_positions[rst_idx] != (cur_byte, rst_idx % 8):
                return False, {"ly_do": f"Sai vị trí restart marker tại MCU {mcu}"}
            rst_idx += 1
            bpos = cur_byte
            bitbuf = 0
            nbits = 0

        for nblocks, dc_fast, dc_slow, ac_fast, ac_slow in plan:
            for _ in range(nblocks):
                while nbits < 16 and bpos < blen:
                    bitbuf = ((bitbuf & 0xFFFF) << 8) | buf[bpos]
                    bpos += 1
                    nbits += 8

                if nbits >= 8:
                    entry = dc_fast[(bitbuf >> (nbits - 8)) & 0xFF]
                else:
                    entry = dc_fast[(bitbuf << (8 - nbits)) & 0xFF] if nbits > 0 else None

                if entry is not None and entry[1] <= nbits:
                    sym, length = entry
                    nbits -= length
                else:
                    sym = -1
                    for length in range(9, 17):
                        if length > nbits:
                            break
                        code = (bitbuf >> (nbits - length)) & ((1 << length) - 1)
                        res = dc_slow.get((length, code))
                        if res is not None:
                            sym = res
                            nbits -= length
                            break
                    if sym < 0:
                        return False, {"ly_do": f"Lỗi mã Huffman DC tại MCU {mcu}"}

                if sym > 11:
                    return False, {"ly_do": f"DC category vượt giới hạn ({sym}) tại MCU {mcu}"}
                if sym > 0:
                    while nbits < sym and bpos < blen:
                        bitbuf = ((bitbuf & 0xFFFF) << 8) | buf[bpos]
                        bpos += 1
                        nbits += 8
                    if nbits < sym:
                        return False, {"ly_do": f"Thiếu bit DC tại MCU {mcu}"}
                    nbits -= sym

                k = 1
                while k < 64:
                    while nbits < 16 and bpos < blen:
                        bitbuf = ((bitbuf & 0xFFFF) << 8) | buf[bpos]
                        bpos += 1
                        nbits += 8

                    if nbits >= 8:
                        entry = ac_fast[(bitbuf >> (nbits - 8)) & 0xFF]
                    else:
                        entry = ac_fast[(bitbuf << (8 - nbits)) & 0xFF] if nbits > 0 else None

                    if entry is not None and entry[1] <= nbits:
                        rs, length = entry
                        nbits -= length
                    else:
                        rs = -1
                        for length in range(9, 17):
                            if length > nbits:
                                break
                            code = (bitbuf >> (nbits - length)) & ((1 << length) - 1)
                            res = ac_slow.get((length, code))
                            if res is not None:
                                rs = res
                                nbits -= length
                                break
                        if rs < 0:
                            return False, {"ly_do": f"Lỗi mã Huffman AC tại MCU {mcu}"}

                    if rs == 0x00:
                        break
                    if rs == 0xF0:
                        k += 16
                        if k >= 64:
                            return False, {"ly_do": f"ZRL tràn 64 hệ số tại MCU {mcu}"}
                        continue

                    run = rs >> 4
                    size = rs & 0x0F
                    if size == 0 or size > 10:
                        return False, {"ly_do": f"AC size bất hợp lệ ({size}) tại MCU {mcu}"}
                    k += run
                    if k >= 64:
                        return False, {"ly_do": f"AC run tràn 64 hệ số tại MCU {mcu}"}
                    while nbits < size and bpos < blen:
                        bitbuf = ((bitbuf & 0xFFFF) << 8) | buf[bpos]
                        bpos += 1
                        nbits += 8
                    if nbits < size:
                        return False, {"ly_do": f"Thiếu bit AC tại MCU {mcu}"}
                    nbits -= size
                    k += 1

    bytes_left = (blen - bpos) + (nbits // 8)
    rem_bits = nbits % 8
    if bytes_left > 1:
        return False, {"ly_do": f"Còn dư quá nhiều dữ liệu sau MCU cuối ({bytes_left} byte)"}
    if rem_bits > 0:
        pad = bitbuf & ((1 << rem_bits) - 1)
        if pad != (1 << rem_bits) - 1 and bytes_left == 0:
            return False, {"ly_do": "Padding cuối entropy không phải chuỗi bit 1"}

    return True, {
        "width": sof["width"],
        "height": sof["height"],
        "total_mcus": total_mcus,
        "entropy_bytes": blen,
    }
