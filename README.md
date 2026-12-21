# hongguo-noad

红果短剧（`com.phoenix.read`）去广告补丁 Skill。把 2026-12-19 的完整逆向成果沉淀为可复用的 WorkBuddy 技能：**app 更新后按语义特征重新定位补丁点，自动完成去广告 smali 补丁 → 回编译 → 签名 → 验证**。

## 原理（一句话）

广告 SDK 被多个业务复用，直接改 SDK 会破坏激励/开屏等功能。因此只改业务层决策闸门：让短剧广告分发恒返回 `SUPPRESS_LANDSCAPE_OUTER`，广告数据被清除、展示分支全部跳过；同时关闭暂停广告开关。激励看广告得金币保持可用。

## 目录结构

```
hongguo-noad/
├── SKILL.md                              # Skill 元数据与工作流
├── scripts/
│   ├── noad_core.py                      # 版本自适应定位 + 方法体替换
│   ├── patch_noad.py                     # 去广告补丁入口（支持 --dry-run）
│   ├── patch_sig_shim.py                 # 重签名副作用：不安全提示置空 + 110 兜底
│   ├── patch_tab_redirect.py             # 底部 tab 重定向到可用页面
│   ├── build_and_sign.py                 # 回编译 + 签名（口令走环境变量）
│   └── verify_noad.py                    # dex + 签名验证
└── references/
    ├── reverse_engineering_notes.md      # 广告模块证据链与补丁点原理
    ├── signature_check_bypass.md         # 110 / 不安全提示 / tab 重定向全链路
    └── workflow.md                       # 完整命令、工具路径、真机部署、验收清单
```

## 安装为 WorkBuddy Skill

将本仓库放到用户级技能目录：

```bash
git clone <本仓库地址> ~/.workbuddy/skills/hongguo-noad
```

之后对话中提到「红果短剧去广告 / 重打补丁 / 更新后去广告」会自动触发。

## 快速使用（app 更新后）

```bash
# 1. 从 MuMu 导出新版 base.apk（见 references/workflow.md）
# 2. 解包
java -Xmx4g -jar apktool.jar d -f -o decoded hongguo_base.apk

# 3. 先复核定位，再打补丁（版本自适应，不写死 dex 编号）
python scripts/patch_noad.py decoded --dry-run
python scripts/patch_noad.py decoded --report patch_report.json

# 4. 回编译 + 签名（口令不入库）
HG_KS_PASS='<你的签名口令>' python scripts/build_and_sign.py decoded out.apk \
  --apktool apktool.jar --java java.exe --ks your.p12 --alias your_alias \
  --apksigner apksigner.bat

# 5. 验证
python scripts/verify_noad.py out_signed.apk --apksigner apksigner.bat
```

## 重签名后症状怎么修

补丁版换了证书，服务端会对部分接口回 `code=110 / ILLEGAL_ACCESS`（响应体没有 data），
于是首页/剧场/商城空态、并弹「当前版本不安全」。这不是去广告补丁的锅——官方包只重签名、
不改 DEX 也一样报错。

```bash
# 去掉「当前版本不安全」提示 + 110 不再抛异常
python scripts/patch_sig_shim.py decoded --blank-unsafe --guard-110

# 把底部 tab 指向不受校验影响的页面（首页→搜索、剧场→热播榜、商城→全部筛选）
python scripts/patch_tab_redirect.py decoded --dry-run
python scripts/patch_tab_redirect.py decoded
```

细节（含一个极易踩的坑：`Intent.setClassName` 的包名必须是 `com.phoenix.read`，
写成 `com.dragon.read` 会让 tab 点了完全没反应）见 `references/signature_check_bypass.md`。

## 装到真机

从模拟器导出的包 native-code 是 `arm64-v8a`，手机可直接装；装不上多半是 **16KB 页对齐**：

```bash
"$BT/zipalign.exe" -P 16 -f 4 out.apk out_aligned.apk   # 注意不能同时用 -p
java -jar "$BT/lib/apksigner.jar" sign ... --v1/v2/v3 true ...
adb uninstall com.phoenix.read && adb install -r out_signed.apk
```

若第 3 步报「未定位到补丁点」，说明新版改了方法签名或混淆名。读 `references/reverse_engineering_notes.md`，用 JADX/REA 按类语义重新定位，再更新 `scripts/noad_core.py` 的特征常量。

## 实测基线

- 版本 `com.phoenix.read` v7.4.9.32（28 dex / 164.8 MB / 签名 CN=novel）
- 3 处去广告 smali 补丁全在 classes28.dex（旧版硬编码位置，仅作历史参考）
- tab 重定向注入 `MainFragmentActivity.X1(BottomTabBarItemType,BottomTabBarItemType,View)V`，
  方法签名稳定、名字随版本变
- 设备矩阵：MuMu Android 15（x86_64 + houdini）与 arm64 真机
- 验证：apksigner v1/v2/v3 通过；连播 5 集无广告；三个重定向页面正常出数据

## 注意事项

- 签名口令、keystore 文件均不入库，仅通过环境变量 / 本地路径传入。
- 必须卸载原版再安装补丁版（签名不同）。
- 大 APK 全量 JADX 会 OOM，按 dex 单独反编译；详见 `references/workflow.md`。
- 本 Skill 仅用于个人自有设备上的应用定制。
