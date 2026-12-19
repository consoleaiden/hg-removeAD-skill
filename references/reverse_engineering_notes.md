# 红果短剧广告模块逆向证据链

基于 `com.phoenix.read` v7.4.9.32（MuMu 模拟器，2026-12-19）。

## 目标概况

- 包名：`com.phoenix.read`，签名 `CN=novel (O=fq)`，v1/v2/v3 签名
- 28 个 dex；广告核心类集中在 classes25/26/28.dex（**版本更新后编号会变，必须按特征定位**）
- 业务广告包：`com.dragon.read.ad.*`
- 广告 SDK：`com.bytedance.adarchitecture` / `com.bytedance.admetaversesdk` / `com.bytedance.pitaya`（CEP 规则引擎）
- 广告 API 域名：`ad.zijieapi.com`，CEP 动态下发插播时机

## 短剧插播广告核心链路

- `com.dragon.read.ad.onestop.seriessdk.dispatcher.a`
  - 横屏广告分发包装类；`e()` 返回 `SeriesAdRuntimeDecision`
  - 枚举值：`ALLOW_PORTRAIT` / `ALLOW_LANDSCAPE_NON_OUTER` / `SUPPRESS_LANDSCAPE_OUTER`
  - `a.e() == SUPPRESS_LANDSCAPE_OUTER` 时：
    - `h0()` 通过 `j93.b.isAdData` 执行 `removeAll` 清除广告数据
    - `Z()` 清空广告容器
    - `D/G/H/k0/r` 等 12 处展示分支全部跳过
  - 关键行（v7.4.9.32）：121/189/227/306/314/323/331/369/432/462/470/490 均基于 `e()!=SUPPRESS`
- `LandscapeSeriesAdDataCleaner$removeFromEpisodes$1`
  - `obj instanceof OneStopAdModel / LandscapeOneStopAdModel / OneStopAdModel.AdRemainNaturalMaterials` 判为广告数据
- `AdPathModel.isAd`：标记广告剧集位置
- 决策工厂：`j93/d.a(IZ)` 返回决策枚举（v7.4.9.32 混淆名）
- 暂停广告开关：`g93/b.a()` 返回 `enablePauseAd` 配置布尔值
  - 配置模型：`com.dragon.read.base.ssconfig.model.SeriesPauseAdConfig`
- 激励广告：`com.dragon.read.ad.reward.impl.HongguoRewardServiceImpl.isAvailable()`
  - **保留**：属用户主动「看广告得金币」功能，改动会影响其它功能正常使用

## 补丁点选择依据

| 补丁点 | 作用 | 稳定性 |
|---|---|---|
| 分发类 `e()` → 恒 `SUPPRESS_LANDSCAPE_OUTER` | 从源头关闭所有横屏/插播广告展示分支 | 高（语义类名稳定） |
| 决策工厂 `(IZ)SeriesAdRuntimeDecision` → 恒 SUPPRESS | 覆盖工厂的全部调用方 | 中（混淆名可能变，按签名+返回类型定位） |
| 暂停开关 `()Z` + `enablePauseAd` → 恒 false | 关闭短剧暂停广告 | 中（按字段引用定位） |

## 为什么不直接改广告 SDK

字节广告 SDK 被多业务复用（信息流、激励、开屏）。只改业务层决策闸门可保证「其它功能正常使用」；改 SDK 会导致推荐/登录/激励等功能异常。

## 验证方法

1. 静态：dex 中确认 `SeriesAdRuntimeDecision` / `SUPPRESS_LANDSCAPE_OUTER` 存在；用 JADX `--single-class` 或 REA `inspect-android-method` 确认方法体已替换
2. 签名：apksigner verify v1/v2/v3
3. 运行时：安装后进入短剧，连播至少 5 集确认无广告；逐项检查首页/剧场/商城/我的、收藏/评论/点赞/分享/选集/倍速/全屏
