#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""红果短剧去广告：定位 + 打补丁。

用法:
  python patch_noad.py <apktool解包目录> [--report 报告.json] [--dry-run]

版本自适应：扫描全部 smali，按语义特征定位广告决策闸门/工厂/暂停开关，
而非硬编码 dex 编号或混淆类名。app 更新后可重复执行（幂等）。
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from noad_core import locate_targets, build_new_body, replace_method  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("decoded_root", help="apktool d 输出的目录")
    ap.add_argument("--report", default="noad_patch_report.json")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not os.path.isdir(args.decoded_root):
        print("ERROR: not a directory:", args.decoded_root)
        return 2

    targets = locate_targets(args.decoded_root)
    kinds = {t["kind"] for t in targets}
    print("定位到 %d 个补丁点: %s" % (len(targets), sorted(kinds)))
    for t in targets:
        print("  [%s] %s | %s" % (t["kind"], t["signature"], t["reason"]))

    missing = {"gate", "factory", "pause"} - kinds
    if missing:
        print("WARNING: 未定位到 %s —— 可能是新版本结构变化，需人工复核。" % sorted(missing))

    report = []
    if not args.dry_run:
        for t in targets:
            new_body = build_new_body(t["kind"], t["signature"])
            ok, msg = replace_method(t["file"], t["signature"], new_body)
            report.append({
                "kind": t["kind"], "file": t["file"],
                "signature": t["signature"], "ok": ok, "msg": msg,
            })
            print("  %s %s -> %s" % ("[OK]" if ok else "[--]", t["kind"], msg))
        with open(args.report, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print("报告已写入:", args.report)

    ok_count = sum(1 for r in report if r["ok"])
    already = sum(1 for r in report if r["msg"] == "ALREADY_PATCHED")
    if report and ok_count + already != len(report):
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
