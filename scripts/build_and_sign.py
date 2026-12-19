#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回编译 + 签名（口令不入库，从环境变量或参数读取）。

用法:
  HG_KS_PASS=<口令> python build_and_sign.py <解包目录> <输出APK> \
      --apktool <apktool.jar> --java <java.exe> \
      --ks <keystore.p12> --alias <alias> [--apksigner <apksigner.bat>]

签名材料通过环境变量传递：HG_KS_PASS / HG_KEY_PASS。
"""
import argparse
import os
import subprocess
import sys


def run(cmd):
    print("+", " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.stdout:
        print(r.stdout[-2000:])
    if r.returncode != 0:
        print(r.stderr[-2000:])
        raise SystemExit(r.returncode)
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("decoded_root")
    ap.add_argument("output_apk")
    ap.add_argument("--apktool", required=True)
    ap.add_argument("--java", required=True)
    ap.add_argument("--ks", required=True)
    ap.add_argument("--alias", required=True)
    ap.add_argument("--apksigner", default="")
    ap.add_argument("--store-type", default="PKCS12")
    args = ap.parse_args()

    store_pass = os.environ.get("HG_KS_PASS") or os.environ.get("HG_STORE_PASS")
    key_pass = os.environ.get("HG_KEY_PASS") or store_pass
    if not store_pass:
        print("ERROR: 请设置环境变量 HG_KS_PASS（签名口令不得写入代码仓库）")
        return 2

    java, apktool = args.java, args.apktool
    run([java, "-Xmx4g", "-jar", apktool, "b", "-o", args.output_apk, args.decoded_root])

    if args.apksigner:
        signed = args.output_apk.replace(".apk", "_signed.apk")
        import shutil
        shutil.copy2(args.output_apk, signed)
        run([args.apksigner, "sign",
             "--ks", args.ks, "--ks-type", args.store_type,
             "--ks-key-alias", args.alias,
             "--ks-pass", "pass:" + store_pass,
             "--key-pass", "pass:" + key_pass,
             "--v1-signing-enabled", "true",
             "--v2-signing-enabled", "true",
             "--v3-signing-enabled", "true", signed])
        run([args.apksigner, "verify", "--verbose", "--print-certs", signed])
        print("签名成品:", signed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
