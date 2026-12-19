#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""红果短剧去广告补丁核心逻辑：版本自适应的补丁点定位与方法体替换。

设计要点：app 更新后 dex 编号、混淆短类名可能变化，因此按「语义特征」定位，
而非硬编码 classes28.dex / j93/d.smali。
"""
import os
import re
import shutil

DECISION = "Lcom/dragon/read/ad/onestop/seriessdk/dispatcher/SeriesAdRuntimeDecision;"
SUPPRESS_FIELD = (
    "Lcom/dragon/read/ad/onestop/seriessdk/dispatcher/"
    "SeriesAdRuntimeDecision;->SUPPRESS_LANDSCAPE_OUTER:"
    + DECISION
)

METHOD_HEAD = ".method "
METHOD_END = ".end method"

# 新方法体：恒返回 SUPPRESS_LANDSCAPE_OUTER
SUPPRESS_BODY_TEMPLATE = """.method {modifiers} {name}{desc}
    .locals 1
    .prologue
    sget-object v0, {field}
    return-object v0
"""

FALSE_BODY_TEMPLATE = """.method {modifiers} {name}{desc}
    .locals 1
    .prologue
    const/4 v0, 0x0
    return v0
"""


def iter_smali_files(root):
    """遍历 apktool 解包目录中的全部 smali 文件。"""
    for dirpath, _dirs, files in os.walk(root):
        for fn in files:
            if fn.endswith(".smali") and not fn.endswith(".orig"):
                yield os.path.join(dirpath, fn)


def read_lines(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.readlines()


def split_method(lines, start):
    """返回 (end_index, body_lines)。"""
    for j in range(start + 1, len(lines)):
        if lines[j].strip() == METHOD_END:
            return j, lines[start:j + 1]
    return None, None


def parse_head(line):
    """解析 .method 行 -> (modifiers, name, desc)。"""
    s = line.strip()
    if not s.startswith(METHOD_HEAD):
        return None
    parts = s[len(METHOD_HEAD):].split()
    if len(parts) < 2:
        return None
    name_desc = parts[-1]
    if "(" not in name_desc or ")" not in name_desc:
        return None
    idx = name_desc.index("(")
    return " ".join(parts[:-1]), name_desc[:idx], name_desc[idx:]


def find_methods(path, predicate):
    """返回满足 predicate(modifiers, name, desc, body_lines) 的方法列表。"""
    lines = read_lines(path)
    out = []
    for i, line in enumerate(lines):
        if not line.startswith(METHOD_HEAD):
            continue
        parsed = parse_head(line)
        if not parsed:
            continue
        end, body = split_method(lines, i)
        if end is None:
            continue
        mods, name, desc = parsed
        if predicate(mods, name, desc, body):
            out.append({
                "file": path,
                "start": i,
                "end": end,
                "modifiers": mods,
                "name": name,
                "desc": desc,
                "body": body,
            })
    return out


def locate_targets(decoded_root):
    """扫描解包目录，定位三类广告补丁点。

    返回 list[dict]，每项含 kind / file / signature / reason。
    """
    results = []
    seen = set()

    def accept(kind, m, reason):
        key = (kind, m["file"], m["name"] + m["desc"])
        if key in seen:
            return
        seen.add(key)
        results.append({
            "kind": kind,
            "file": m["file"],
            "signature": ".method " + m["modifiers"] + " " + m["name"] + m["desc"],
            "reason": reason,
        })

    for path in iter_smali_files(decoded_root):
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except OSError:
            continue

        # 快速过滤：只有含关键枚举/字段的文件才细看
        has_suppress = SUPPRESS_FIELD.encode() in raw
        has_pause = b"enablePauseAd" in raw

        # 幂等兼容：已打补丁文件字段被移除，从 .orig 备份判定
        orig_path = path + ".orig"
        patched_pause = False
        if not has_pause and os.path.exists(orig_path):
            try:
                with open(orig_path, "rb") as f:
                    patched_pause = b"enablePauseAd" in f.read()
            except OSError:
                pass

        if not has_suppress and not has_pause and not patched_pause:
            continue

        # 1) 短剧横屏广告总闸门：返回决策枚举且方法体引用 SUPPRESS
        if has_suppress:
            for m in find_methods(path, lambda mo, n, d, b:
                                  d.endswith(DECISION) and any(SUPPRESS_FIELD in x for x in b)):
                body_len = len(m["body"])
                # 闸门方法体通常远大于工厂方法；取最大者
                accept("gate", m, "返回 SeriesAdRuntimeDecision 且引用 SUPPRESS 枚举，方法体 %d 行" % body_len)

        # 2) 决策工厂：static (IZ) 返回决策枚举
        if has_suppress:
            for m in find_methods(path, lambda mo, n, d, b:
                                  "static" in mo and d == "(IZ)" + DECISION):
                accept("factory", m, "静态 (IZ) 决策工厂，返回 SeriesAdRuntimeDecision")

        # 3) 暂停广告开关：()Z 且方法体引用 enablePauseAd（或已打补丁）
        if has_pause or patched_pause:
            for m in find_methods(path, lambda mo, n, d, b:
                                  "static" in mo and d == "()Z" and
                                  (any("enablePauseAd" in x for x in b) or patched_pause)):
                accept("pause", m,
                       "静态方法引用 enablePauseAd 配置字段%s" %
                       ("（依据 .orig 备份，已打补丁）" if patched_pause else ""))

    # gate 可能命中多个（工厂也引用 SUPPRESS）；仅保留方法体最长者作为总闸门
    gates = [r for r in results if r["kind"] == "gate"]
    if len(gates) > 1:
        def body_len(r):
            lines = read_lines(r["file"])
            m = next((x for x in find_methods(r["file"], lambda mo, n, d, b:
                      r["signature"] == ".method " + mo + " " + n + d)), None)
            return len(m["body"]) if m else 0
        gates.sort(key=body_len, reverse=True)
        keep = gates[0]
        results = [r for r in results if r["kind"] != "gate" or r is keep]

    return results


def replace_method(path, signature, new_body):
    """替换指定方法体。返回 (ok, msg)。"""
    lines = read_lines(path)
    sig = signature.strip()
    start = None
    for i, line in enumerate(lines):
        if line.strip() == sig:
            start = i
            break
    if start is None:
        return False, "SIGNATURE_NOT_FOUND"
    end = None
    for j in range(start + 1, len(lines)):
        if lines[j].strip() == METHOD_END:
            end = j
            break
    if end is None:
        return False, "END_METHOD_NOT_FOUND"
    old = "".join(lines[start:end + 1])
    if old.strip() == new_body.strip():
        return False, "ALREADY_PATCHED"
    backup = path + ".orig"
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
    new_lines = lines[:start] + [new_body] + lines[end + 1:]
    with open(path, "w", encoding="utf-8") as f:
        f.writelines(new_lines)
    return True, "REPLACED %d lines" % (end - start + 1)


def build_new_body(kind, signature):
    parsed = parse_head(signature)
    if not parsed:
        raise ValueError("bad signature: " + signature)
    mods, name, desc = parsed
    if kind in ("gate", "factory"):
        return SUPPRESS_BODY_TEMPLATE.format(
            modifiers=mods, name=name, desc=desc, field=SUPPRESS_FIELD)
    if kind == "pause":
        return FALSE_BODY_TEMPLATE.format(modifiers=mods, name=name, desc=desc)
    raise ValueError("unknown kind: " + kind)
