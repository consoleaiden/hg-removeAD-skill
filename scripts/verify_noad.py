#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证去广告补丁：dex 层校验 + 签名校验。

用法:
  python verify_noad.py <已签名APK> [--apksigner apksigner.bat]
"""
import argparse
import os
import subprocess
import sys
import zipfile

DECISION = b"Lcom/dragon/read/ad/onestop/seriessdk/dispatcher/SeriesAdRuntimeDecision;"
SUPPRESS = b"SUPPRESS_LANDSCAPE_OUTER"
PAUSE_CFG = b"enablePauseAd"


def check_dex(apk):
    hits = {"decision": 0, "suppress": 0, "pause_cfg": 0, "dex_count": 0}
    with zipfile.ZipFile(apk) as z:
        for name in z.namelist():
            if not name.endswith(".dex"):
                continue
            hits["dex_count"] += 1
            data = z.read(name)
            hits["decision"] += data.count(DECISION)
            hits["suppress"] += data.count(SUPPRESS)
            hits["pause_cfg"] += data.count(PAUSE_CFG)
    return hits


def check_signature(apk, apksigner):
    if not apksigner or not os.path.exists(apksigner):
        return "SKIPPED (未指定 apksigner)"
    try:
        r = subprocess.run([apksigner, "verify", "--verbose", "--print-certs", apk],
                           capture_output=True, text=True, timeout=120)
        return "PASS" if r.returncode == 0 else "FAIL: " + (r.stderr or r.stdout)[:500]
    except Exception as e:
        return "ERROR: " + str(e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("apk")
    ap.add_argument("--apksigner", default="")
    args = ap.parse_args()

    hits = check_dex(args.apk)
    print("DEX 校验:", hits)
    ok = hits["decision"] > 0 and hits["suppress"] > 0
    print("DEX 结论:", "PASS" if ok else "FAIL (广告决策类/枚举缺失)")
    print("签名校验:", check_signature(args.apk, args.apksigner))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
