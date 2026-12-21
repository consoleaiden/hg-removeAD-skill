#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""底部导航 tab 重定向补丁（版本自适应）。

背景
----
重签名后服务端会返回 ``code=110 / ILLEGAL_ACCESS``，导致首页/剧场/商城拿到空数据，
表现为「网络出错，请点击重试」。而搜索页、排行榜、筛选页不依赖该接口，一切正常。
本补丁把底部 tab 的点击重定向到这三个可用页面。

注入点
------
``MainFragmentActivity.X1(BottomTabBarItemType newTab, BottomTabBarItemType oldTab, View)``
—— tab 被点击时唯一回调（方法名会随版本变化，脚本按 **方法签名** 定位，不按名字）。

命中条件：``p1 == <枚举常量>`` → ``startActivity(Intent(package, 目标Activity))`` → ``return-void``。

用法
----
    python patch_tab_redirect.py <解包目录> --dry-run
    python patch_tab_redirect.py <解包目录>
    python patch_tab_redirect.py <解包目录> \
        --route "VideoSeriesFeedTab=com.dragon.read.component.biz.impl.HongguoSearchActivity" \
        --route "BookStore=com.dragon.read.kmp.shortvideo.distribution.ShortSeriesKmpRankingActivity"

--route 支持一次写多个枚举（逗号分隔），用于枚举名不确定时兜底：
    --route "ShopMall,UgcTab=com.dragon.read.component.biz.impl.bookmall.filter.SeriesFilterActivity"

--no-default-routes 可清空内置默认路由，只用 --route 指定的。

坑（务必看）
------------
1. ``Intent.setClassName`` 的包名必须是 **AndroidManifest 的 package**（``com.phoenix.read``），
   不能写 ``com.dragon.read``。写错 → ``ActivityTaskManager: START ... result code=-92``，
   点击后静默无反应（看起来像「tab 点不动」）。
2. 注入必须放在 ``.prologue`` / ``.locals`` 之后、原逻辑之前，且 ``.locals`` 不能小于 3。
3. 本补丁会拦截 tab 的选中切换，底部指示器不再跟随高亮——属预期行为。

走查
----
注入后日志核对（MuMu / 真机通用）：

    adb logcat -d | grep "ActivityTaskManager.*START" | tail

应能看到 ``cmp=com.phoenix.read/<目标Activity> ... result code=0``。
"""
import argparse
import io
import os
import re
import sys

BEGIN = "# ===== TAB_REDIRECT_PATCH BEGIN ====="
END = "# ===== TAB_REDIRECT_PATCH END ====="

# tab 点击回调签名（方法名随版本变，签名稳定）
X1_DESC = ("(Lcom/dragon/read/rpc/model/BottomTabBarItemType;"
           "Lcom/dragon/read/rpc/model/BottomTabBarItemType;"
           "Landroid/view/View;)V")

# 实测（v7.4.9.32）：底部四个 tab 依次为 首页/剧场/商城/我的，
# 枚举与位置的对应关系并不直观——首页 = VideoSeriesFeedTab，剧场 = BookStore。
DEFAULT_ROUTES = [
    # 首页 -> 搜索页（数据不受 110 影响）
    ("VideoSeriesFeedTab", "com.dragon.read.component.biz.impl.HongguoSearchActivity"),
    # 剧场 -> 红果热播榜/排行
    ("BookStore", "com.dragon.read.kmp.shortvideo.distribution.ShortSeriesKmpRankingActivity"),
    # 商城 -> 全部筛选
    ("ShopMall", "com.dragon.read.component.biz.impl.bookmall.filter.SeriesFilterActivity"),
]


def read_text(path):
    with io.open(path, "r", encoding="utf-8", errors="ignore") as fh:
        return fh.read()


def write_text(path, text):
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def manifest_package(decoded_root):
    mf = os.path.join(decoded_root, "AndroidManifest.xml")
    if not os.path.isfile(mf):
        return None
    m = re.search(r'package="([^"]+)"', read_text(mf))
    return m.group(1) if m else None


def find_main_activity(decoded_root):
    """按 class 声明定位 MainFragmentActivity.smali。"""
    target = ".class public final Lcom/dragon/read/pages/main/MainFragmentActivity;"
    alt = "Lcom/dragon/read/pages/main/MainFragmentActivity;"
    for dirpath, _dirnames, filenames in os.walk(decoded_root):
        if not dirpath.replace("\\", "/").startswith(os.path.join(decoded_root, "smali").replace("\\", "/")):
            continue
        for name in filenames:
            if name != "MainFragmentActivity.smali":
                continue
            path = os.path.join(dirpath, name)
            head = read_text(path)[:2000]
            if target in head or alt in head:
                return path
    return None


def find_method_span(lines, desc):
    """返回 (start_idx, end_idx) —— 方法行下标区间，含 .end method。"""
    for i, line in enumerate(lines):
        if line.startswith(".method ") and desc in line:
            for j in range(i, len(lines)):
                if lines[j].startswith(".end method"):
                    return i, j
            return None
    return None


def locals_count(lines, start):
    for i in range(start, min(start + 8, len(lines))):
        m = re.match(r"\s*\.locals\s+(\d+)", lines[i])
        if m:
            return int(m.group(1)), i
    return None, None


def strip_old_block(lines):
    out, skipping = [], False
    for line in lines:
        if line.strip() == BEGIN:
            skipping = True
            continue
        if line.strip() == END:
            skipping = False
            continue
        if not skipping:
            out.append(line)
    return out


def build_block(pkg, routes):
    """routes: [(enum_name, activity_class)] -> smali 文本行。"""
    lines = [BEGIN]
    for idx, (enum_name, cls) in enumerate(routes):
        label = "trp_next_%d" % idx
        lines += [
            "    # %s -> %s" % (enum_name, cls),
            "    sget-object v0, Lcom/dragon/read/rpc/model/BottomTabBarItemType;->%s:Lcom/dragon/read/rpc/model/BottomTabBarItemType;" % enum_name,
            "    if-ne p1, v0, :%s" % label,
            "    new-instance v0, Landroid/content/Intent;",
            "    invoke-direct {v0}, Landroid/content/Intent;-><init>()V",
            '    const-string v1, "%s"' % pkg,
            '    const-string v2, "%s"' % cls,
            "    invoke-virtual {v0, v1, v2}, Landroid/content/Intent;->setClassName(Ljava/lang/String;Ljava/lang/String;)Landroid/content/Intent;",
            "    invoke-virtual {p0, v0}, Landroid/app/Activity;->startActivity(Landroid/content/Intent;)V",
            "    return-void",
            "    :%s" % label,
        ]
    lines.append(END)
    return [l + "\n" for l in lines]


def verify_enum_exists(decoded_root, enum_name):
    """确认枚举常量存在，避免注入后 VerifyError。"""
    needle = "Lcom/dragon/read/rpc/model/BottomTabBarItemType;->%s:" % enum_name
    for dirpath, _d, filenames in os.walk(decoded_root):
        for name in filenames:
            if name != "BottomTabBarItemType.smali":
                continue
            if needle in read_text(os.path.join(dirpath, name)):
                return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("decoded_root")
    ap.add_argument("--route", action="append", default=[],
                    metavar="ENUM[,ENUM2]=com.pkg.Activity")
    ap.add_argument("--no-default-routes", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    root = args.decoded_root
    pkg = manifest_package(root)
    if not pkg:
        print("ERROR: 读不到 AndroidManifest.xml 的 package 属性")
        return 2
    print("package:", pkg)

    routes = [] if args.no_default_routes else list(DEFAULT_ROUTES)
    for spec in args.route:
        if "=" not in spec:
            print("ERROR: --route 格式应为 ENUM=com.pkg.Activity ->", spec)
            return 2
        left, cls = spec.split("=", 1)
        for enum_name in [x.strip() for x in left.split(",") if x.strip()]:
            routes.append((enum_name, cls.strip()))

    if not routes:
        print("ERROR: 没有可用路由")
        return 2

    # 枚举存在性校验
    ok_routes = []
    for enum_name, cls in routes:
        if verify_enum_exists(root, enum_name):
            ok_routes.append((enum_name, cls))
        else:
            print("WARN: 枚举不存在，跳过:", enum_name)
    if not ok_routes:
        print("ERROR: 全部枚举都不存在，版本结构可能已变，请复核 BottomTabBarItemType")
        return 3

    path = find_main_activity(root)
    if not path:
        print("ERROR: 未找到 MainFragmentActivity.smali")
        return 3
    print("target:", path)

    lines = read_text(path).splitlines(True)
    span = find_method_span(lines, X1_DESC)
    if not span:
        print("ERROR: 未找到 tab 点击回调（签名 %s），版本结构已变" % X1_DESC)
        print("       用 REA 反编译 MainFragmentActivity 找新的 (BottomTabBarItemType,BottomTabBarItemType,View)V")
        return 3
    start, _end = span
    nlocals, locals_line = locals_count(lines, start)
    if nlocals is None:
        print("ERROR: 方法缺少 .locals，无法安全注入")
        return 3
    if nlocals < 3:
        print("ERROR: .locals=%d 不足 3，需先扩寄存器" % nlocals)
        return 3
    print("method line:", start + 1, "locals:", nlocals)

    body = strip_old_block(lines)
    # 重算插入点（strip 后行号可能前移）
    span = find_method_span(body, X1_DESC)
    if not span:
        print("ERROR: 清理旧补丁后定位失败")
        return 3
    start, _end = span
    _n, locals_line = locals_count(body, start)
    insert_at = (locals_line if locals_line is not None else start) + 1

    block = build_block(pkg, ok_routes)
    for line in body[insert_at:insert_at + 3]:
        if line.strip() == ".prologue":
            insert_at += 1
            break

    new_lines = body[:insert_at] + block + body[insert_at:]
    print("routes:")
    for enum_name, cls in ok_routes:
        print("   %-22s -> %s" % (enum_name, cls))

    if args.dry_run:
        print("--- 预览注入块 ---")
        sys.stdout.write("".join(block))
        return 0

    bak = path + ".bak_tabredirect"
    if not os.path.isfile(bak):
        write_text(bak, "".join(lines))
        print("备份:", bak)

    write_text(path, "".join(new_lines))
    print("PATCH OK ->", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
