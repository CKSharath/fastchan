"""SCTE-35 splice_info_section: encode splice_insert / time_signal, decode, CRC-32/MPEG-2.

Reference: ANSI/SCTE 35 (Digital Program Insertion Cueing Message). Only the
fields used for ad breaks are implemented; descriptors are parsed generically.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field


def crc32_mpeg2(data: bytes) -> int:
    """CRC-32/MPEG-2: poly 0x04C11DB7, init 0xFFFFFFFF, no reflection, no final XOR."""
    crc = 0xFFFFFFFF
    for b in data:
        crc ^= b << 24
        for _ in range(8):
            crc = ((crc << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if crc & 0x80000000 else (crc << 1) & 0xFFFFFFFF
    return crc


class BitWriter:
    def __init__(self):
        self.bits: list[int] = []

    def put(self, value: int, n: int) -> None:
        for i in range(n - 1, -1, -1):
            self.bits.append((value >> i) & 1)

    def bytes(self) -> bytes:
        assert len(self.bits) % 8 == 0, f"not byte aligned: {len(self.bits)} bits"
        return bytes(int("".join(map(str, self.bits[i:i + 8])), 2) for i in range(0, len(self.bits), 8))


class BitReader:
    def __init__(self, data: bytes):
        self.data, self.pos = data, 0

    def get(self, n: int) -> int:
        v = 0
        for _ in range(n):
            byte = self.data[self.pos // 8]
            v = (v << 1) | ((byte >> (7 - self.pos % 8)) & 1)
            self.pos += 1
        return v

    def bytes_(self, n: int) -> bytes:
        assert self.pos % 8 == 0
        b = self.data[self.pos // 8:self.pos // 8 + n]
        self.pos += 8 * n
        return b


def _splice_time(w: BitWriter, pts: int | None) -> None:
    if pts is None:
        w.put(0, 1); w.put(0x7F, 7)
    else:
        w.put(1, 1); w.put(0x3F, 6); w.put(pts & ((1 << 33) - 1), 33)


def _section(command_type: int, command: bytes, pts_adjustment: int = 0) -> bytes:
    body = BitWriter()
    body.put(0, 8)            # protocol_version
    body.put(0, 1)            # encrypted_packet
    body.put(0, 6)            # encryption_algorithm
    body.put(pts_adjustment, 33)
    body.put(0, 8)            # cw_index
    body.put(0xFFF, 12)       # tier
    body.put(len(command), 12)  # splice_command_length
    body.put(command_type, 8)
    b = body.bytes() + command + b"\x00\x00"  # descriptor_loop_length = 0
    section_length = len(b) + 4               # + CRC
    head = BitWriter()
    head.put(0xFC, 8); head.put(0, 1); head.put(0, 1); head.put(3, 2); head.put(section_length, 12)
    data = head.bytes() + b
    return data + crc32_mpeg2(data).to_bytes(4, "big")


def splice_insert(event_id: int, out_of_network: bool, pts: int | None = None, duration: float | None = None,
                  unique_program_id: int = 1, auto_return: bool = True) -> bytes:
    """splice_insert(): cue-out (out_of_network=True, with break duration) or cue-in."""
    w = BitWriter()
    w.put(event_id & 0xFFFFFFFF, 32)
    w.put(0, 1); w.put(0x7F, 7)                    # cancel=0, reserved
    w.put(1 if out_of_network else 0, 1)
    w.put(1, 1)                                    # program_splice_flag
    w.put(1 if duration is not None else 0, 1)     # duration_flag
    w.put(1 if pts is None else 0, 1)              # splice_immediate_flag
    w.put(1, 1)                                    # event_id_compliance_flag
    w.put(0x7, 3)                                  # reserved
    if pts is not None:
        _splice_time(w, pts)
    if duration is not None:
        w.put(1 if auto_return else 0, 1); w.put(0x3F, 6); w.put(int(round(duration * 90000)), 33)
    w.put(unique_program_id, 16); w.put(0, 8); w.put(0, 8)  # avail_num, avails_expected
    return _section(0x05, w.bytes())


def time_signal(pts: int | None) -> bytes:
    w = BitWriter()
    _splice_time(w, pts)
    return _section(0x06, w.bytes())


@dataclass
class SpliceInfo:
    command_type: int
    command_name: str
    pts_adjustment: int
    crc_ok: bool
    fields: dict = field(default_factory=dict)
    descriptors: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"command_type": self.command_type, "command": self.command_name, "pts_adjustment": self.pts_adjustment,
                "crc_ok": self.crc_ok, **self.fields, "descriptors": self.descriptors}


def _read_splice_time(r: BitReader) -> int | None:
    if r.get(1):
        r.get(6)
        return r.get(33)
    r.get(7)
    return None


def decode(data: bytes | str) -> SpliceInfo:
    """Decode bytes, hex ('0xFC30...') or base64 ('/DA...')."""
    if isinstance(data, str):
        s = data.strip()
        data = bytes.fromhex(s[2:] if s.lower().startswith("0x") else s) if all(
            c in "0123456789abcdefABCDEFx" for c in s) else base64.b64decode(s)
    r = BitReader(data)
    if r.get(8) != 0xFC:
        raise ValueError("not a splice_info_section (table_id != 0xFC)")
    r.get(1); r.get(1); r.get(2)
    section_length = r.get(12)
    total = 3 + section_length
    crc_ok = crc32_mpeg2(data[:total - 4]) == int.from_bytes(data[total - 4:total], "big")
    r.get(8)                       # protocol_version
    if r.get(1):
        raise ValueError("encrypted SCTE-35 not supported")
    r.get(6)
    pts_adj = r.get(33)
    r.get(8); r.get(12)
    cmd_len = r.get(12)
    ctype = r.get(8)
    names = {0x00: "splice_null", 0x04: "splice_schedule", 0x05: "splice_insert", 0x06: "time_signal",
             0x07: "bandwidth_reservation", 0xFF: "private_command"}
    f: dict = {}
    start = r.pos
    if ctype == 0x05:
        f["splice_event_id"] = r.get(32)
        f["cancel"] = bool(r.get(1)); r.get(7)
        if not f["cancel"]:
            f["out_of_network"] = bool(r.get(1))
            program = r.get(1)
            dur_flag = r.get(1)
            immediate = r.get(1)
            f["splice_immediate"] = bool(immediate)
            r.get(1); r.get(3)
            if program and not immediate:
                f["pts_time"] = _read_splice_time(r)
            if not program:
                for _ in range(r.get(8)):
                    r.get(8)
                    if not immediate:
                        _read_splice_time(r)
            if dur_flag:
                f["auto_return"] = bool(r.get(1)); r.get(6)
                f["break_duration"] = r.get(33) / 90000
            f["unique_program_id"] = r.get(16); f["avail_num"] = r.get(8); f["avails_expected"] = r.get(8)
    elif ctype == 0x06:
        f["pts_time"] = _read_splice_time(r)
    if cmd_len != 0xFFF:
        r.pos = start + 8 * cmd_len
    descs = []
    loop = r.get(16)
    end = r.pos + 8 * loop
    while r.pos < end:
        tag, ln = r.get(8), r.get(8)
        payload = r.bytes_(ln)
        d = {"tag": tag, "length": ln, "identifier": payload[:4].decode("latin1")}
        if tag == 0x02 and len(payload) >= 9:  # segmentation_descriptor (partial)
            d["segmentation_event_id"] = int.from_bytes(payload[4:8], "big")
        descs.append(d)
    if "pts_time" in f and f["pts_time"] is not None:
        f["pts_seconds"] = round(((f["pts_time"] + pts_adj) % (1 << 33)) / 90000, 6)
    return SpliceInfo(ctype, names.get(ctype, hex(ctype)), pts_adj, crc_ok, f, descs)


def to_hex(b: bytes) -> str:
    return "0x" + b.hex().upper()


def to_b64(b: bytes) -> str:
    return base64.b64encode(b).decode()
