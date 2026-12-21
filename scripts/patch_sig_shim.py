#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重签名副作用的三处抑制补丁（版本自适应）。

背景
----
重签名后证书指纹变化，服务端对部分接口返回 ``{"code":"110","message":"ILLEGAL_ACCESS"}``，
客户端表现为两类症状：

1. 弹「当前版本不安全，请到正规应用市场下载」（字符串资源 ``d2q``）
2. 首页/剧场/商城空态「网络出错，请点击重试」（110 响应没有 data 载荷）

本脚本处理 1 + 兜底 2：

* ``--blank-unsafe``  把「当前版本不安全…」字符串置空（只改 res，覆盖所有引用点）
* ``--guard-110``     在 ``NetReqUtil.assertRspDataOk(Ljava/lang/Object;ZI)V`` 入口，
                      当错误码参数 == 110 时直接 return-void，不再抛 ErrorCodeException

注意：``--guard-110`` 只是让 110 不抛异常，**不会把数据变出来**（110 响应体本来就没有
data），所以页面仍会是空态。真正绕开 110 的方案是 tab 重定向（见 patch_tab_redirect.py）。

用法
----
    python patch_sig_shim.py <解包目录> --dry-run
    python patch_sig_shim.py <解包目录> --blank-unsafe --guard-110
    python patch_sig_shim.py <解包目录> --blank-text "当前版本不安全"
"""
import argparse
import glob
import io
import os
import re
import sys

DEFAULT_TEXT = "当前版本不安全"
BEGIN = "# ===== SIG_SHIM_110 BEGIN ====="
END = "# ===== SIG_SHIM_110 END ====="
ASSERT_DESC = "assertRspDataOk(Ljava/lang/Object;ZI)V"


def read_text(path):
    with io.open(path, "r", encoding="utf-8", errors="ignore") as fh:
        return fh.read()


def write_text(path, text):
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def blank_strings(root, text, dry_run):
    """把所有 values*/strings.xml 中匹配 text 的字符串置空。"""
    hits = 0
    for path in glob.glob(os.path.join(root, "res", "values*", "strings.xml")):
        src = read_text(path)
        # <string name="d2q">当前版本不安全，请到正规应用市场下载</string>
        pattern = re.compile(
            r'(<string\s+name="[^"]+"[^>]*>)([^<]*' + re.escape(text) + r'[^<]*)(</string>)')
        new_src, n = pattern.subn(lambda m: m.group(1) + m.group(3), src)
        if n:
            print("  %s: 置空 %d 处" % (path.replace("\\", "/"), n))
            hits += n
            if not dry_run:
                write_text(path, new_src)
    if not hits:
        print("  WARN: 未找到包含「%s」的字符串资源（可能已被置空或换了文案）" % text)
    return hits


def find_assert_method(root):
    """返回 (path, start_idx, end_idx, locals_line) 或 None。"""
    for dirpath, _d, filenames in os.walk(root):
        if os.sep + "smali" not in dirpath.replace("/", os.sep):
            continue
        for name in filenames:
            if not name.endswith(".smali"):
                continue
            path = os.path.join(dirpath, name)
            try:
                if ASSERT_DESC not in read_text(path):
                    continue
            except OSError:
                continue
            lines = read_text(path).splitlines(True)
            for i, line in enumerate(lines):
                if line.startswith(".method") and ASSERT_DESC in line:
                    for j in range(i, len(lines)):
                        if lines[j].startswith(".end method"):
                            return path, i, j, lines
    return None


def patch_guard(root, dry_run):
    found = find_assert_method(root)
    if not found:
        print("  WARN: 未找到 %s，跳过 110 兜底" % ASSERT_DESC)
        return False
    path, start, _end, lines = found
    print("  target:", path.replace("\\", "/"), "line", start + 1)

    # 清理旧块
    clean, skipping = [], False
    for line in lines:
        if line.strip() == BEGIN:
            skipping = True
            continue
        if line.strip() == END:
            skipping = False
            continue
        if not skipping:
            clean.append(line)

    # 重定位
    for i, line in enumerate(clean):
        if line.startswith(".method") and ASSERT_DESC in line:
            start = i
            break

    nlocals, locals_line = None, None
    for i in range(start, min(start + 8, len(clean))):
        m = re.match(r"\s*\.locals\s+(\d+)", clean[i])
        if m:
            nlocals, locals_line = int(m.group(1)), i
            break
    if nlocals is None:
        print("  ERROR: 方法无 .locals，跳过")
        return False
    if nlocals < 1:
        print("  ERROR: .locals=0，需要至少 1 个寄存器才能做 110 比较；先扩 .locals")
        return False

    insert_at = locals_line + 1
    for i in range(insert_at, min(insert_at + 3, len(clean))):
        if clean[i].strip() == ".prologue":
            insert_at = i + 1
            break

    block = [
        "    " + BEGIN + "\n",
        "    # code==110 (ILLEGAL_ACCESS, 重签名误报) 视为成功，不抛异常\n",
        "    const/16 v0, 0x6e\n",
        "    if-ne p2, v0, :sigshim_ok\n",
        "    return-void\n",
        "    :sigshim_ok\n",
        "    " + END + "\n",
    ]
    out = clean[:insert_at] + block + clean[insert_at:]
    if dry_run:
        print("  --- 预览 ---")
        sys.stdout.write("".join(block))
    else:
        bak = path + ".bak_sigshim"
        if not os.path.isfile(bak):
            write_text(bak, "".join(lines))
        write_text(path, "".join(out))
        print("  PATCH OK")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("decoded_root")
    ap.add_argument("--blank-unsafe", action="store_true", help="置空「当前版本不安全」字符串")
    ap.add_argument("--blank-text", default=DEFAULT_TEXT, help="自定义要置空的提示文案关键词")
    ap.add_argument("--guard-110", action="store_true", help="assertRspDataOk 中 110 直接返回")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not (args.blank_unsafe or args.guard_110):
        print("请至少指定 --blank-unsafe 或 --guard-110")
        return 2

    if args.blank_unsafe:
        print("[1] 置空不安全提示字符串")
        blank_strings(args.decoded_root, args.blank_text, args.dry_run)

    if args.guard_110:
        print("[2] 110 兜底")
        patch_guard(args.decoded_root, args.dry_run)

    print("完成" + ("（dry-run，未落盘）" if args.dry_run else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
