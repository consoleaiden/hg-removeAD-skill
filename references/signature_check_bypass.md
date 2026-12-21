# 重签名副作用：110 / 不安全提示 / tab 重定向

补丁版重签名后另有一套症状，与去广告补丁本身无关。本文记录完整证据链与已落地解法。
基线：`com.phoenix.read` v7.4.9.32，官方证书 `CN=novel, O=fq`（SHA-1 `73cd22a6…`）。

## 一、症状与根因

| 症状 | 触发条件 | 真因 |
|---|---|---|
| 弹「当前版本不安全，请到正规应用市场下载」 | 进入搜索页等页面 | 客户端拿到 `code=110`，把字符串资源 `d2q` 作为提示文案 |
| 首页/剧场/商城空态「网络出错，请点击重试」，重试无效 | 重签名后首次加载 | 服务端对 `bookmall/tab/v` 等接口返回 `{"code":"110","message":"ILLEGAL_ACCESS"}`，**响应体没有 data** |

关键日志：

```text
code=110 url=https://reading.snssdk.com/reading/bookapi/bookmall/tab/v
data={"code":"110","message":"ILLEGAL_ACCESS"}
```

### 根因锁定实验（决定性）

取**官方原版 APK，只重签名、DEX 一个字节都不改**，安装后剧场页同样「网络出错」。
→ 问题 100% 来自证书指纹变化，与去广告 smali 改动无关。

## 二、客户端错误链路

```text
NetReqUtil.assertRspDataOk(Ljava/lang/Object;ZI)V   # 全局响应校验，code==110 抛 ErrorCodeException
        ↓
cz6.m.n(View, Throwable)                            # 错误视图处理
        if (errorCodeException.code == 110) {
            text = context.getString(R.string.d2q); # 0x7f06149c
            state = "empty";
        }
        commonErrorView.setErrorText(text);
```

- `d2q` = `0x7f06149c`，唯一定义「当前版本不安全，请到正规应用市场下载」
- `cz6.m.n` 在 `code == 110` 时把 `d2q` 塞进错误视图

## 三、已尝试且无效的方案（避免重复踩）

| 方案 | 结果 | 原因 |
|---|---|---|
| 内联官方签名证书给安全 SDK 上报 | 仍返回 110 | 数美 `ms/bd/c/v3.smali`、`b3.smali` 里早已内联官方 `cert.der`（839 B，SHA-1 与官方一致），说明 Java 层不参与最终判定 |
| 全局 `Signature.toByteArray()` hook / 替换 | 无效果 | dex 里 Java 层几乎没有签名读取点 |
| Frida 动态注入验证 | 环境不可用 | MuMu Android 15 + houdini（x86_64 宿主转译 arm64），`frida-server` 报 `unable to load libart.so` |
| 仅补安全头 `x-security-argus` | 仍 110 | 判定不只看该头 |
| `assertRspDataOk` 吞掉 110 异常 | 页面仍空态 | 110 响应**没有 data**，吞异常只是把错误页换成空白 |

> 结论：服务端校验落在 native 加固层（`libmetasec_ml.so` 仅导出 `JNI_OnLoad`，静态分析受限）。
> 在没有 arm64 真机 + 正常 Frida 环境、或官方私钥的前提下，**正面绕过不可行**。

## 四、可行解法：tab 重定向

搜索页、排行榜、筛选页不走被拒接口，内容完全正常（已运行时验证）。因此把底部
tab 的点击重定向到这三个页面，绕过空态区域。

### 注入点

`com.dragon.read.pages.main.MainFragmentActivity`

```java
public final void X1(BottomTabBarItemType targetCheckedTab,   // p1 新 tab
                     BottomTabBarItemType currentTab,          // p2 旧 tab
                     View view)                                // p3
```

选它的理由：

- 是 tab 被点击时的**唯一回调**（方法内有 `"onClick: targetCheckedTab = "` 日志）
- 冷启动不经过它（冷启动默认 tab 由别的路径设置），不会一开 app 就弹页面
- 方法名随版本变，但**签名稳定**：`(BottomTabBarItemType;BottomTabBarItemType;Landroid/view/View;)V`

### 三个目标页面（可直接 `am start`，无需 extras）

| 目标 | Activity |
|---|---|
| 搜索页 | `com.dragon.read.component.biz.impl.HongguoSearchActivity` |
| 排行（红果热播榜） | `com.dragon.read.kmp.shortvideo.distribution.ShortSeriesKmpRankingActivity` |
| 全部筛选 | `com.dragon.read.component.biz.impl.bookmall.filter.SeriesFilterActivity` |

### 枚举 ↔ 底部位置（实测，反直觉）

底部顺序为 首页 / 剧场 / 商城 / 我的，但枚举名对不上：

| 位置 | 枚举常量 |
|---|---|
| 首页 | `VideoSeriesFeedTab` |
| 剧场 | `BookStore` |
| 商城 | `ShopMall`（未命中时可能是 `UgcTab`，用 `--route` 多写几个兜底） |

枚举全集：`BookCategory / BookShelf / BookStore / Community / LuckyBenefit / Member /
MyProfile / Novel / ShopMall / UgcTab / UnknownTabBar / VideoSeriesFeedTab`。

### 注入代码

```smali
sget-object v0, Lcom/dragon/read/rpc/model/BottomTabBarItemType;->VideoSeriesFeedTab:Lcom/dragon/read/rpc/model/BottomTabBarItemType;
if-ne p1, v0, :trp_next_0
new-instance v0, Landroid/content/Intent;
invoke-direct {v0}, Landroid/content/Intent;-><init>()V
const-string v1, "com.phoenix.read"          # ← 必须是 Manifest package
const-string v2, "com.dragon.read.component.biz.impl.HongguoSearchActivity"
invoke-virtual {v0, v1, v2}, Landroid/content/Intent;->setClassName(Ljava/lang/String;Ljava/lang/String;)Landroid/content/Intent;
invoke-virtual {p0, v0}, Landroid/app/Activity;->startActivity(Landroid/content/Intent;)V
return-void
:trp_next_0
```

### 最容易踩的坑：包名

`setClassName` 的第一个参数必须是 **AndroidManifest 的 `package`**（`com.phoenix.read`），
不能写代码包名 `com.dragon.read`。写错的表现极具误导性——**点击 tab 完全没反应**：

```text
I/ActivityTaskManager: START u0 {cmp=com.dragon.read/.kmp.shortvideo...ShortSeriesKmpRankingActivity}
                       ... result code=-92
```

排查口诀：tab 点不动 → 先看 `logcat | grep ActivityTaskManager.*START` 的 `cmp=` 和 `result code`。

## 五、不安全提示

`res/values/strings.xml` 里把 `d2q` 置空即可覆盖所有引用点（toast / 错误视图）：

```xml
<string name="d2q"></string>
```

比逐个改调用点更省事，且不受混淆名变化影响。

## 六、验收

- [ ] `logcat | grep ActivityTaskManager.*START` 出现三条 `result code=0`，`cmp=com.phoenix.read/...`
- [ ] 点首页 → 搜索页；点剧场 → 热播榜；点商城 → 全部筛选
- [ ] 三个页面均正常出数据，无空态
- [ ] 无「当前版本不安全」提示
- [ ] 「我的」tab 行为不变
