---
name: hongguo-noad
description: 红果短剧（com.phoenix.read）去广告补丁技能。When the user asks to remove or skip video ads in 红果短剧, patch an updated 红果短剧 APK, rebuild the no-ad version, or reapply the ad-blocking smali patch after an app update, use this skill. Covers ad-module analysis, version-adaptive smali patching, rebuilding/signing, MuMu deployment and runtime verification.
agent_created: true
---

# 红果短剧去广告补丁

## 目的

在红果短剧（`com.phoenix.read`）中关闭短剧播放过程中的插播/横屏/暂停广告，同时保持其它功能（首页、剧场、商城、激励看广告得金币等）正常。提供版本自适应的 smali 补丁流程，以便 app 更新后快速重打补丁。

## 触发场景

- 用户要求去除/屏蔽/跳过红果短剧的视频广告
- 用户提供新版红果短剧 APK，要求重做去广告补丁
- 用户要求验证某 APK 是否已含去广告补丁

## 核心原则

1. **只改业务层决策闸门，不动广告 SDK**。广告 SDK 被激励/开屏等复用，改 SDK 会破坏其它功能。
2. **版本自适应定位**。app 更新后 dex 编号与混淆短类名会变，禁止硬编码 `classes28.dex` 或 `j93/d.smali` 路径。用 `scripts/noad_core.py` 按语义特征扫描。
3. **保留激励广告**（`HongguoRewardServiceImpl.isAvailable()`），它是用户主动触发的奖励功能。
4. **口令不入库**。签名口令只通过环境变量传入。

## 工作流

### 步骤 1：导出目标 APK

从 MuMu 模拟器导出（ADB 端口常不通，用共享目录 ↔ `/mnt/shared/MuMuShared`）：

```bash
MM="/d/Program Files/Netease/MuMu/nx_main/mumu-cli.exe"
"$MM" sh -v 0 --cmd "pm path com.phoenix.read"          # 取 base.apk 路径
"$MM" sh -v 0 --cmd "cp <base.apk> /mnt/shared/MuMuShared/Download/hongguo_base.apk"
```

宿主机共享目录：`C:/Users/Administrator/Documents/MuMu共享文件夹/Download/`

### 步骤 2：解包

```bash
java -Xmx4g -jar apktool_2.9.3.jar d -f -o <解码目录> hongguo_base.apk
```

### 步骤 3：定位 + 打补丁

```bash
python scripts/patch_noad.py <解码目录> --report patch_report.json
```

脚本自动定位三类补丁点（先 `--dry-run` 复核）：
- 广告决策闸门 `e()` → 恒 `SUPPRESS_LANDSCAPE_OUTER`
- 决策工厂 `(IZ)SeriesAdRuntimeDecision` → 恒 SUPPRESS
- 暂停广告开关（引用 `enablePauseAd`）→ 恒 false

若报 `WARNING: 未定位到 ...`，读 `references/reverse_engineering_notes.md` 手工复核新版本结构，必要时更新 `noad_core.py` 的特征。

### 步骤 4：回编译 + 签名

```bash
HG_KS_PASS=<签名口令> python scripts/build_and_sign.py <解码目录> <输出.apk> \
  --apktool <apktool.jar> --java <java.exe> \
  --ks <keystore.p12> --alias <alias> --apksigner <apksigner.bat>
```

### 步骤 5：验证

静态 + 运行时验证，详见 `references/workflow.md`。

- 静态：`python scripts/verify_noad.py <已签名.apk> --apksigner <apksigner.bat>`
- 运行时：卸载原版 → 安装补丁版 → 连播 5 集确认无广告 + 全功能检查

## 资源

- `scripts/noad_core.py`：版本自适应定位、方法体替换核心逻辑
- `scripts/patch_noad.py`：补丁入口
- `scripts/build_and_sign.py`：回编译与签名（口令走环境变量）
- `scripts/verify_noad.py`：dex + 签名验证
- `references/reverse_engineering_notes.md`：广告模块证据链、类名/方法签名、补丁原理
- `references/workflow.md`：完整操作命令、工具路径、MuMu 操作与验证清单
