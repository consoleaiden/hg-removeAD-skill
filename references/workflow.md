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

### 备选通道：MuMuManager（`mumu-cli` 不支持 `--vmindex` 时）

```bash
MGR="/d/Program Files/Netease/MuMu/nx_main/MuMuManager.exe"
"$MGR" info --vmindex 0                                                   # 查 adb_port / 状态
"$MGR" sh --vmindex 0 --cmd "dumpsys package com.phoenix.read | grep versionName"
"$MGR" sh --vmindex 0 --cmd "pm install -r /sdcard/Download/app_signed.apk"
"$MGR" sh --vmindex 0 --cmd "logcat -c"
"$MGR" sh --vmindex 0 --cmd "am start -n com.phoenix.read/com.dragon.read.pages.splash.SplashActivity"
"$MGR" sh --vmindex 0 --cmd "input tap 112 1540"                          # 900x1600 屏，四个 tab x≈112/337/562/787
"$MGR" sh --vmindex 0 --cmd "dumpsys window | grep mCurrentFocus"
"$MGR" sh --vmindex 0 --cmd "screencap -p /sdcard/Download/shot.png"
```

`monkey -p com.phoenix.read` 常拉不起应用（停在桌面），用显式 launcher 的 `am start -n` 更可靠。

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

## 真机（arm64）发布要点

从模拟器导出的 base.apk **不是 x86 专用包**。红果短剧在 MuMu 里跑的是 `arm64-v8a` 库，
由 houdini 转译执行。先确认，别凭模拟器猜：

```bash
BT="/d/Android/Sdk/build-tools/35.0.0"
"$BT/aapt2.exe" dump badging out_signed.apk | grep -E "native-code|minSdk|targetSdk"
# native-code: 'arm64-v8a'   ← 手机可直接装
```

若真出现 `native-code: 'x86_64'`，说明拿到的是模拟器专用分体包：从官网/应用商店拉
**同版本号**的 arm64 全量包，先对它解包重打补丁，或只替换 `lib/arm64-v8a/` 下同名 `.so`。

### 16KB 页对齐（Android 15 真机装不上/装后崩溃的首要原因）

`targetSdk=35` 的包在 16KB page size 设备上要求 `.so` 按 16KB 对齐。`zipalign -p 4`
只做 4KB 对齐，装到这类机型会报 `INSTALL_FAILED_INVALID_APK` 或解析失败。
`-P` 与 `-p` **不能同时用**：

```bash
# 正确：16KB 页对齐（不带 -p）
"$BT/zipalign.exe" -P 16 -f 4 app_unsigned.apk app_aligned.apk
"$BT/zipalign.exe" -c -P 16 -v 4 app_aligned.apk | tail -3   # Verification succesful
```

ELF 段自身的 `p_align` 也要够 16384。快速体检（官方包本身就有几个 4KB 的第三方库，
只要数量和官方一致就不算我们引入的问题）：

```bash
python - <<'PY'
import zipfile,struct
z=zipfile.ZipFile('app_aligned.apk')
bad=[]
for n in z.namelist():
    if not (n.startswith('lib/arm64-v8a/') and n.endswith('.so')): continue
    d=z.read(n)
    e_phoff=struct.unpack_from('<Q',d,0x20)[0]; es=struct.unpack_from('<H',d,0x36)[0]
    num=struct.unpack_from('<H',d,0x38)[0]
    al=[]
    for i in range(num):
        o=e_phoff+i*es
        if struct.unpack_from('<I',d,o)[0]==1: al.append(struct.unpack_from('<Q',d,o+48)[0])
    if al and max(al)<16384: bad.append((n,hex(max(al))))
print('4KB-only libs:',len(bad))
for x in bad[:10]: print(' ',x)
PY
```

### 签名与安装

```bash
# v1+v2+v3 全开，v4 不需要
java -jar "$BT/lib/apksigner.jar" sign --ks ks.p12 --ks-type PKCS12 \
  --ks-key-alias <alias> --ks-pass "pass:$PW" --key-pass "pass:$PW" \
  --v1-signing-enabled true --v2-signing-enabled true --v3-signing-enabled true \
  --out app_signed.apk app_aligned.apk
java -jar "$BT/lib/apksigner.jar" verify -v app_signed.apk    # v1/v2/v3 均 true
```

真机安装：

```bash
adb uninstall com.phoenix.read          # 签名不同，必须先卸载（会清数据）
adb install -r app_signed.apk           # ~180MB，USB2 约 1-2 分钟
```

用微信/QQ 传 APK 常被改名或截断，导致「解析包错误」——用数据线、网盘直链或 Adb 推送。

## 大 APK 的坑

- JADX 全量反编译 28 dex / 165MB 会 OOM 或崩在边缘 DEX；按 dex 单独反编译。
- REA `inspect-android-class/method` 对该包反复超时/OOM；用 dex 字符串校验 + 运行时截图替代。
- apktool 解包/回编译需数分钟，用后台任务 + 日志跟踪。
