---
name: hongguo-noad
description: 红果短剧（com.phoenix.read）去广告与重签名修复技能。When the user asks to remove or skip video ads in 红果短剧, patch an updated 红果短剧 APK, rebuild the no-ad version, reapply the ad-blocking smali patch after an app update, fix "当前版本不安全"/"网络出错，请点击重试" after resigning, or redirect bottom tabs to working pages, use this skill. Covers ad-module analysis, version-adaptive smali patching, signature-check workarounds, tab redirection, rebuilding/signing, and phone (arm64 / 16KB page) or MuMu deployment.
agent_created: true
---

# 红果短剧去广告 + 重签名修复

## 目的

在红果短剧（`com.phoenix.read`）中关闭短剧播放过程中的插播/横屏/暂停广告，并处理
**重签名后的连带症状**（110 / 不安全提示 / 空态），使补丁版在真机上可用。

三条独立补丁线，按需组合：

| 线 | 脚本 | 作用 |
|---|---|---|
| 去广告 | `scripts/patch_noad.py` | 关闭插播/横屏/暂停广告，保留激励广告 |
| 重签名副作用 | `scripts/patch_sig_shim.py` | 去掉「当前版本不安全」提示；110 不再抛异常 |
| tab 重定向 | `scripts/patch_tab_redirect.py` | 把底部 tab 指向不受校验影响的页面 |

## 触发场景

- 去除/屏蔽/跳过红果短剧视频广告；新版 APK 重打去广告补丁
- 补丁版弹「当前版本不安全，请到正规应用市场下载」
- 补丁版首页/剧场/商城显示「网络出错，请点击重试」，重试无效
- 想把底部 tab 改成能正常用的页面（搜索页/排行/筛选）
- 模拟器上能用、手机装不上或装后异常

## 核心原则

1. **只改业务层决策闸门，不动广告 SDK**。广告 SDK 被激励/开屏复用，改 SDK 会破坏其它功能。
2. **版本自适应定位**。dex 编号与混淆短类名随版本变，禁止硬编码 `classes28.dex` / `j93/d.smali`。
   用签名（方法 descriptor）而非名字定位。
3. **保留激励广告**（`HongguoRewardServiceImpl.isAvailable()`）。
4. **口令不入库**。签名口令只走 `HG_KS_PASS` 环境变量。
5. **先判断 110 是不是自己造的**。只重签名、不改 DEX 的官方包同样报错 → 属签名校验，不是去广告补丁的锅。

## 工作流

### 步骤 0：确认 ABI 与目标设备

```bash
"$BT/aapt2.exe" dump badging base.apk | grep native-code
# arm64-v8a → 手机可装（模拟器里的 ARM 包靠 houdini 转译，不是 x86 专用包）
```

### 步骤 1：导出目标 APK

```bash
MM="/d/Program Files/Netease/MuMu/nx_main/MuMuManager.exe"
"$MM" sh --vmindex 0 --cmd "pm path com.phoenix.read"
"$MM" sh --vmindex 0 --cmd "cp <base.apk> /sdcard/Download/hongguo_base.apk"
```

宿主机共享目录：`C:/Users/Administrator/Documents/MuMu共享文件夹/Download/`

### 步骤 2：解包

```bash
java -Xmx6g -jar apktool_2.9.3.jar d -f -o decoded_sig hongguo_base.apk
```

### 步骤 3：打补丁（每条都可 `--dry-run` 先复核）

```bash
# 3.1 去广告
python scripts/patch_noad.py decoded_sig --dry-run
python scripts/patch_noad.py decoded_sig --report patch_report.json

# 3.2 重签名副作用
python scripts/patch_sig_shim.py decoded_sig --blank-unsafe --guard-110

# 3.3 tab 重定向（可选，用于绕开 110 空态）
python scripts/patch_tab_redirect.py decoded_sig --dry-run
python scripts/patch_tab_redirect.py decoded_sig
```

`patch_tab_redirect.py` 默认路由（实测枚举 ↔ 位置反直觉，已按正确对应写好）：

| 底部位置 | 枚举常量 | 跳到 |
|---|---|---|
| 首页 | `VideoSeriesFeedTab` | `HongguoSearchActivity` |
| 剧场 | `BookStore` | `ShortSeriesKmpRankingActivity` |
| 商城 | `ShopMall` | `SeriesFilterActivity` |

枚举名不确定时用 `--route "ShopMall,UgcTab=<cls>"` 多写几个兜底。

### 步骤 4：回编译 + 16KB 对齐 + 签名

```bash
java -Xmx6g -jar apktool_2.9.3.jar b decoded_sig -o app_unsigned.apk
"$BT/zipalign.exe" -P 16 -f 4 app_unsigned.apk app_aligned.apk   # 注意：不能带 -p
java -jar "$BT/lib/apksigner.jar" sign ... --v1/v2/v3 true ... --out app_signed.apk app_aligned.apk
```

### 步骤 5：验证

- 静态：`python scripts/verify_noad.py app_signed.apk --apksigner <apksigner.bat>`
- 字节码：`dexdump -d classesN.dex` 确认注入块进入最终 dex
- 运行时（模拟器）：`logcat | grep ActivityTaskManager.*START` 看 `result code=0`
- 运行时（真机）：`adb uninstall` → `adb install` → 逐项点 tab 验证

## 资源

- `scripts/noad_core.py`：广告补丁点版本自适应定位
- `scripts/patch_noad.py`：去广告补丁入口
- `scripts/patch_sig_shim.py`：不安全提示置空 + 110 兜底
- `scripts/patch_tab_redirect.py`：底部 tab 重定向（按方法签名定位）
- `scripts/build_and_sign.py`：回编译与签名（口令走环境变量）
- `scripts/verify_noad.py`：dex + 签名验证
- `references/reverse_engineering_notes.md`：广告模块证据链、补丁点原理
- `references/signature_check_bypass.md`：110 根因、无效方案清单、tab 重定向全细节
- `references/workflow.md`：完整命令、工具路径、真机 16KB 对齐、MuMu 操作、验收清单
