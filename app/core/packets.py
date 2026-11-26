# -*- coding: utf-8 -*-
"""Icom LAN（ICOM 网络电台）UDP 报文编解码。

报文通用头（16 字节，控制类）：
    偏移 0  u32 LE  报文总长度
    偏移 4  u16 LE  类型
    偏移 6  u16 LE  序号
    偏移 8  u32 BE  发送方 ID（0x10000 | 本地端口）
    偏移12  u32 BE  接收方 ID

握手：客户端 0x03（你在吗）-> 电台 0x04（在，附带电台 ID）-> 客户端 0x06（就绪）
保活：0x05（PING，0x15 字节，第 0x10 字节 0=请求 1=应答，每 0.5 s）
空闲：0x00 控制帧（序号递增），每 100 ms 一次，防止 NAT/防火墙超时
登录：0x70（0x80 字节，含编码后的用户名/密码），电台回 0x60 长度报文（含 token）
Token：0x30（0x40 字节，magic 2=正常 5=续期 1=注销）
CI-V 端口信息：0x80 长度 0x90 报文（采样率/端口/编译名），电台回 0x50（CI-V 端口）
CI-V 数据：0xC1 为子类型，0x15 字节头 + CI-V 流
音频：0x0010/0x0011（见 audio 模块说明）
"""
from __future__ import annotations

import random
import struct
from dataclasses import dataclass
from typing import Optional, Tuple

# ---- 报文类型 ----
T_CONTROL = 0x00          # 控制/空闲
T_ARE_YOU_THERE = 0x03
T_ARE_YOU_READY = 0x04
T_READY = 0x06
T_PING = 0x05
T_RETRANSMIT = 0x07
T_CIV = 0xC1
T_LOGIN = 0x70
T_TOKEN = 0x30
T_CONNINFO = 0x80
T_STATUS = 0x50
T_STREAM = 0x01C0
T_AUDIO = 0x0010        # 电台 -> 客户端（接收音频）
T_AUDIO_TX = 0x0011     # 客户端 -> 电台（发射音频）
T_AUDIO_START = 0x0100  # 客户端声明音频回送端口

AUDIO_RATE = 48000
AUDIO_CHANNELS = 1
AUDIO_SAMPLE_BYTES = 2
AUDIO_PACKET_SAMPLES = 480          # 10 ms @ 48 kHz（与真机一致的经验值，可调）

# 凭据编码置换表（兼容实现 icom_radio.py / sat_tracker 内一致，MD5 = 9af57e2e5b4220d721d5337e70493dd3）
PASSCODE_SEQUENCE = bytes([
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0x47, 0x5D, 0x4C, 0x42, 0x66, 0x20, 0x23, 0x46, 0x4E, 0x57, 0x45, 0x3D, 0x67, 0x76, 0x60, 0x41,
    0x62, 0x39, 0x59, 0x2D, 0x68, 0x7E, 0x7C, 0x65, 0x7D, 0x49, 0x29, 0x72, 0x73, 0x78, 0x21, 0x6E,
    0x5A, 0x5E, 0x4A, 0x3E, 0x71, 0x2C, 0x2A, 0x54, 0x3C, 0x3A, 0x63, 0x4F, 0x43, 0x75, 0x27, 0x79,
    0x5B, 0x35, 0x70, 0x48, 0x6B, 0x56, 0x6F, 0x34, 0x32, 0x6C, 0x30, 0x61, 0x6D, 0x7B, 0x2F, 0x4B,
    0x64, 0x38, 0x2B, 0x2E, 0x50, 0x40, 0x3F, 0x55, 0x33, 0x37, 0x25, 0x77, 0x24, 0x26, 0x74, 0x6A,
    0x28, 0x53, 0x4D, 0x69, 0x22, 0x5C, 0x44, 0x31, 0x36, 0x58, 0x3B, 0x7A, 0x51, 0x5F, 0x52, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
])


def encode_credentials(text: str) -> bytes:
    """兼容实现凭据编码：每字符按 (ord+i)%127 查置换表，最多 16 字符。"""
    out = bytearray()
    for i, ch in enumerate(text[:16]):
        p = ord(ch) + i
        if p > 126:
            p = 32 + p % 127
        out.append(PASSCODE_SEQUENCE[p])
    return bytes(out)


_REVERSE_SEQ = None


def _reverse_table():
    global _REVERSE_SEQ
    if _REVERSE_SEQ is None:
        rev = {}
        for idx, v in enumerate(PASSCODE_SEQUENCE):
            if 32 <= idx < 128 and v and v not in rev:
                rev[v] = idx
        _REVERSE_SEQ = rev
    return _REVERSE_SEQ


def decode_credentials(data: bytes) -> str:
    """反向解出明文用户名/密码（用于服务器端展示与密码校验）。

    编码时 p = ord(c)+i；p>126 时 p = 32 + p%127。因此每个字节对应两个候选字符，
    取落在可打印 ASCII 区间的那个（两者不会同时合法）。
    """
    rev = _reverse_table()
    out = []
    for i, b in enumerate(data):
        if b == 0:
            break
        idx = rev.get(b)
        if idx is None:
            out.append("?")
            continue
        candidates = (idx - i, idx + 95 - i)
        chosen = "?"
        for c in candidates:
            if 32 <= c < 127:
                chosen = chr(c)
                break
        out.append(chosen)
    return "".join(out)


def header(length: int, ptype: int, seq: int, my_id: int, remote_id: int) -> bytes:
    return struct.pack("<IHH", length, ptype, seq) + struct.pack(">II", my_id, remote_id)


def build_control(ptype: int, seq: int, my_id: int, remote_id: int) -> bytes:
    return header(16, ptype, seq, my_id, remote_id)


def build_ping(seq: int, my_id: int, remote_id: int, reply: bool = False) -> bytes:
    pkt = bytearray(0x15)
    struct.pack_into("<I", pkt, 0, 0x15)
    struct.pack_into("<H", pkt, 4, T_PING)
    struct.pack_into("<H", pkt, 6, seq)
    struct.pack_into(">I", pkt, 8, my_id)
    struct.pack_into(">I", pkt, 12, remote_id)
    pkt[0x10] = 0x01 if reply else 0x00
    return bytes(pkt)


def build_login(seq: int, my_id: int, remote_id: int, user: str, password: str,
                token_request: int, auth_seq: int, computer: str = "rtlbridge") -> bytes:
    pkt = bytearray(0x80)
    struct.pack_into("<I", pkt, 0, 0x80)
    struct.pack_into("<H", pkt, 4, T_CONTROL)
    struct.pack_into("<H", pkt, 6, seq)
    struct.pack_into(">I", pkt, 8, my_id)
    struct.pack_into(">I", pkt, 12, remote_id)
    struct.pack_into("<I", pkt, 0x10, T_LOGIN)
    pkt[0x14] = 0x01
    pkt[0x15] = 0x00
    struct.pack_into("<H", pkt, 0x16, auth_seq)
    struct.pack_into("<H", pkt, 0x1A, token_request)
    enc_u = encode_credentials(user)
    enc_p = encode_credentials(password)
    pkt[0x40:0x40 + len(enc_u)] = enc_u
    pkt[0x50:0x50 + len(enc_p)] = enc_p
    name = computer.encode("ascii", "replace")[:8]
    pkt[0x60:0x60 + len(name)] = name
    return bytes(pkt)


def build_token(seq: int, my_id: int, remote_id: int, magic: int,
                token_request: int, token: int, auth_seq: int) -> bytes:
    pkt = bytearray(0x40)
    struct.pack_into("<I", pkt, 0, 0x40)
    struct.pack_into("<H", pkt, 4, T_CONTROL)
    struct.pack_into("<H", pkt, 6, seq)
    struct.pack_into(">I", pkt, 8, my_id)
    struct.pack_into(">I", pkt, 12, remote_id)
    struct.pack_into("<I", pkt, 0x10, T_TOKEN)
    pkt[0x14] = 0x01
    pkt[0x15] = magic & 0xFF
    struct.pack_into("<H", pkt, 0x16, auth_seq)
    struct.pack_into("<H", pkt, 0x1A, token_request)
    struct.pack_into("<I", pkt, 0x1C, token)
    struct.pack_into(">H", pkt, 0x24, 0x0798)
    return bytes(pkt)


def build_conninfo(seq: int, my_id: int, remote_id: int, token_request: int, token: int,
                   auth_seq: int, civ_port: int, audio_port: int, computer: str = "rtlbridge") -> bytes:
    pkt = bytearray(0x90)
    struct.pack_into("<I", pkt, 0, 0x90)
    struct.pack_into("<H", pkt, 4, T_CONTROL)
    struct.pack_into("<H", pkt, 6, seq)
    struct.pack_into(">I", pkt, 8, my_id)
    struct.pack_into(">I", pkt, 12, remote_id)
    struct.pack_into("<I", pkt, 0x10, T_CONNINFO)
    pkt[0x14] = 0x01
    pkt[0x15] = 0x03
    struct.pack_into("<H", pkt, 0x16, auth_seq)
    struct.pack_into("<H", pkt, 0x1A, token_request)
    struct.pack_into("<I", pkt, 0x1C, token)
    struct.pack_into("<H", pkt, 0x27, 0x8010)
    name = computer.encode("ascii", "replace")[:15]
    pkt[0x40:0x40 + len(name)] = name
    struct.pack_into(">I", pkt, 0x74, AUDIO_RATE)
    struct.pack_into(">I", pkt, 0x78, AUDIO_RATE)
    struct.pack_into(">I", pkt, 0x7C, civ_port)
    struct.pack_into(">I", pkt, 0x80, audio_port)
    struct.pack_into(">I", pkt, 0x84, AUDIO_PACKET_SAMPLES)
    pkt[0x88] = 0x01
    return bytes(pkt)


def build_open_stream(seq: int, my_id: int, remote_id: int, civ_seq: int, open_stream: bool = True) -> bytes:
    pkt = bytearray(0x16)
    struct.pack_into("<I", pkt, 0, 0x16)
    struct.pack_into("<H", pkt, 4, T_CONTROL)
    struct.pack_into("<H", pkt, 6, seq)
    struct.pack_into(">I", pkt, 8, my_id)
    struct.pack_into(">I", pkt, 12, remote_id)
    struct.pack_into("<H", pkt, 0x10, T_STREAM)
    struct.pack_into(">H", pkt, 0x13, civ_seq)
    pkt[0x15] = 0x04 if open_stream else 0x00
    return bytes(pkt)


def build_civ(seq: int, my_id: int, remote_id: int, civ_seq: int, payload: bytes) -> bytes:
    """CI-V 透传报文：0x15 字节头 + 原始 CI-V 流。"""
    total = 0x15 + len(payload)
    pkt = bytearray(total)
    struct.pack_into("<I", pkt, 0, total)
    struct.pack_into("<H", pkt, 4, T_CONTROL)
    struct.pack_into("<H", pkt, 6, seq)
    struct.pack_into(">I", pkt, 8, my_id)
    struct.pack_into(">I", pkt, 12, remote_id)
    pkt[0x10] = T_CIV
    struct.pack_into("<H", pkt, 0x11, len(payload))
    struct.pack_into(">H", pkt, 0x13, civ_seq)
    pkt[0x15:] = payload
    return bytes(pkt)


def build_audio(seq: int, my_id: int, remote_id: int, pcm: bytes, ptype: int = T_AUDIO) -> bytes:
    """音频报文：16 字节头 + 16bit 小端 PCM。

    注：Icom LAN 音频报文格式在公开资料中不完全一致，这里采用
    “16 字节通用头 + PCM” 的实现，并已在自己的客户端/服务器之间互通；
    与真机/ICOM 网络电台协议 的互通性属实验性（详见协议说明“未验证项”）。
    """
    total = 16 + len(pcm)
    pkt = bytearray(total)
    struct.pack_into("<I", pkt, 0, total)
    struct.pack_into("<H", pkt, 4, ptype)
    struct.pack_into("<H", pkt, 6, seq & 0xFFFF)
    struct.pack_into(">I", pkt, 8, my_id)
    struct.pack_into(">I", pkt, 12, remote_id)
    pkt[16:] = pcm
    return bytes(pkt)


@dataclass
class Packet:
    length: int
    ptype: int
    seq: int
    my_id: int
    remote_id: int
    payload: bytes
    raw: bytes

    @property
    def sub_type(self) -> Optional[int]:
        """控制类报文的业务类型（0x70/0x30/0x80/0x01C0/0xC1…）。"""
        if self.ptype != T_CONTROL:
            return self.ptype
        if len(self.raw) >= 8 and len(self.raw) >= 0x12:
            if self.raw[0x10] == T_CIV:
                return T_CIV
            if len(self.raw) >= 0x14:
                v = struct.unpack_from("<I", self.raw, 0x10)[0]
                if v in (T_LOGIN, T_TOKEN, T_CONNINFO, T_STREAM):
                    return v
        return self.ptype


def parse(data: bytes) -> Optional[Packet]:
    if len(data) < 16:
        return None
    length, ptype, seq = struct.unpack_from("<IHH", data, 0)
    my_id, remote_id = struct.unpack_from(">II", data, 8)
    return Packet(length=length, ptype=ptype, seq=seq, my_id=my_id,
                  remote_id=remote_id, payload=data[16:], raw=data)


def make_my_id(port: int) -> int:
    return (port & 0xFFFF) | 0x10000


def random_token_request() -> int:
    return random.randint(0, 0xFFFF)
