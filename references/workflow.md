# 完整工作流与命令参考

## 工具路径（2026-12-19 实测环境）

| 工具 | 路径 |
|---|---|
| REA | `C:\Users\Administrator\.rea\rea.cmd` (v7.0.0) |
| apktool | `<work>/tools/apktool_2.9.3.jar`（GitHub 下载失败时用 bitbucket 源） |
| JADX CLI | `C:\Users\Administrator\WorkBuddy\2026-11-23-16-38-19\tools\jadx\lib\jadx-1.5.0-all.jar` |
| JDK | `D:/Android/jdk21/jdk-21.0.13+9/bin/` |
| apksigner | `D:/Android/Sdk/build-tools/35.0.0/apksigner.bat` |
| MuMu CLI | `/d/Program Files/Netease/MuMu/nx_main/mumu-cli.exe` |
| 共享目录 | 宿主 `C:\Users\Administrator\Documents\MuMu共享文件夹` ↔ Android `/mnt/shared/MuMuShared` |

## 导出与解包

```bash
MM="/d/Program Files/Netease/MuMu/nx_main/mumu-cli.exe"
"$MM" sh -v 0 --cmd "pm path com.phoenix.read"
"$MM" sh -v 0 --cmd "cp <base.apk> /mnt/shared/MuMuShared/Download/hongguo_base.apk"
JAVA="D:/Android/jdk21/jdk-21.0.13+9/bin/java.exe"
"$JAVA" -Xmx4g -jar apktool_2.9.3.jar d -f -o decoded hongguo_base.apk
```

大 APK（28 dex / 165MB）全量 JADX 会 OOM。改为按 dex 单独反编译：

```bash
python - <<'PY'
import zipfile
z=zipfile.ZipFile("hongguo_base.apk")
for n in z.namelist():
    if n.endswith(".dex"):
        open(n,"wb").write(z.read(n))
PY
"$JAVA" -Xmx3g -cp jadx-1.5.0-all.jar jadx.cli.JadxCLI -d out28 -j 2 --no-res classes28.dex
```

## 打补丁

```bash
python scripts/patch_noad.py decoded --dry-run     # 复核定位
python scripts/patch_noad.py decoded --report patch_report.json
```

每个被改的 `.smali` 会备份为 `.smali.orig`。脚本幂等，可重复执行。

## 回编译与签名

```bash
export HG_KS_PASS='<签名口令>'
python scripts/build_and_sign.py decoded hongguo_noad_unsigned.apk \
  --apktool apktool_2.9.3.jar --java "$JAVA" \
  --ks <keystore.p12> --alias <alias> \
  --apksigner "D:/Android/Sdk/build-tools/35.0.0/apksigner.bat"
```

注意：补丁后签名与原签名不同，必须先卸载原版再安装。

## MuMu 安装与启动

```bash
MM="/d/Program Files/Netease/MuMu/nx_main/mumu-cli.exe"
"$MM" sh -v 0 --cmd "pm uninstall com.phoenix.read"
cp hongguo_noad_signed.apk "/c/Users/Administrator/Documents/MuMu共享文件夹/Download/"
"$MM" sh -v 0 --cmd "pm install -r /mnt/shared/MuMuShared/Download/hongguo_noad_signed.apk"
"$MM" control -v 0 app launch --package com.phoenix.read
```

- 不要直接用 root shell `am start`，会返回 `result code=-92`；用 `control app launch`。
- `mumu-cli sh` 对含空格复合命令解析有缺陷，尽量用单条简单命令。
- ADB 调试为 local 模式时端口不通，用 `mumu-cli sh` 通道。

## 截图验证

```bash
"$MM" sh -v 0 --cmd "screencap -p /sdcard/shot.png"
"$MM" sh -v 0 --cmd "cp /sdcard/shot.png /mnt/shared/MuMuShared/Download/shot.png"
cp "/c/Users/Administrator/Documents/MuMu共享文件夹/Download/shot.png" ./shot.png
```

## 验收清单

- [ ] apksigner verify 显示 v1/v2/v3 通过
- [ ] `verify_noad.py` DEX 校验 PASS
- [ ] 应用启动无崩溃，首页/剧场/商城/我的正常
- [ ] 进入短剧播放页连播 ≥5 集无广告
- [ ] 收藏/评论/点赞/分享/选集/倍速/全屏正常
- [ ] 激励看广告得金币入口仍可用（未改动）
- [ ] 原版 APK 已备份到 `hongguo_base_backup.apk`

## 大 APK 的坑

- JADX 全量反编译 28 dex / 165MB 会 OOM 或崩在边缘 DEX；按 dex 单独反编译。
- REA `inspect-android-class/method` 对该包反复超时/OOM；用 dex 字符串校验 + 运行时截图替代。
- apktool 解包/回编译需数分钟，用后台任务 + 日志跟踪。
