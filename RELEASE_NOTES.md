# Codex 像素哨塔 v1.0.1：完整功能与界面截图

这是面向 Windows 的 Minecraft 像素风 Codex 本机会话看板。此次更新重点提供逐项功能说明和运行界面预览。

**[打开项目主页](https://github.com/Steven595/codex-pixel-watchtower) · [查看完整功能说明](https://github.com/Steven595/codex-pixel-watchtower/blob/main/docs/功能说明.md) · [查看 72 项功能与全部截图索引](https://github.com/Steven595/codex-pixel-watchtower/blob/main/release_materials/screenshots/full-feature-catalog/功能截图索引.md)**

## 运行界面预览

下图均为实际 Tkinter 窗口截图，使用隔离的合成会话和演示消息，没有发送 Codex 消息。点击图片可查看原尺寸；完整 45 张截图按功能逐项列在上方截图索引中。

| 会话首页 | 内嵌单聊 |
|---|---|
| [![会话首页：活动筛选、状态提醒与像素头像](https://raw.githubusercontent.com/Steven595/codex-pixel-watchtower/main/release_materials/screenshots/full-feature-catalog/01-home-overview.png)](https://raw.githubusercontent.com/Steven595/codex-pixel-watchtower/main/release_materials/screenshots/full-feature-catalog/01-home-overview.png) | [![内嵌单聊：消息记录和草稿](https://raw.githubusercontent.com/Steven595/codex-pixel-watchtower/main/release_materials/screenshots/full-feature-catalog/10-single-chat-view.png)](https://raw.githubusercontent.com/Steven595/codex-pixel-watchtower/main/release_materials/screenshots/full-feature-catalog/10-single-chat-view.png) |

| 项目组协作侧栏 | 模拟像素办公室 |
|---|---|
| [![项目组协作侧栏：成员头像与群聊界面](https://raw.githubusercontent.com/Steven595/codex-pixel-watchtower/main/release_materials/screenshots/full-feature-catalog/18-project-sidebar.png)](https://raw.githubusercontent.com/Steven595/codex-pixel-watchtower/main/release_materials/screenshots/full-feature-catalog/18-project-sidebar.png) | [![模拟像素办公室：工位与会议室](https://raw.githubusercontent.com/Steven595/codex-pixel-watchtower/main/release_materials/screenshots/full-feature-catalog/32-office-layout.png)](https://raw.githubusercontent.com/Steven595/codex-pixel-watchtower/main/release_materials/screenshots/full-feature-catalog/32-office-layout.png) |

## 功能摘要

- **会话首页：**按活跃时间或最新 N 条筛选，查看运行状态、执行计划和阻塞提问提醒；支持固定、屏蔽和恢复聊天。
- **像素头像：**每个聊天稳定分配卡通头像，按忙碌／空闲状态显示动画。
- **内嵌单聊：**查看消息、保留草稿、发送文本并回答支持的问题；可跳转到对应 VS Code 会话。
- **项目组侧栏：**在主窗口右侧选择成员、分工和汇总；支持成员头像、停止协作和收起侧栏。
- **Token 用量：**展示本地日志统计的滚动 Token/s 和当日用量。
- **模拟办公室：**浏览工位、会议室和装饰性成员动画。

功能清单中同时说明每个项目对应的截图及验证边界。所有 45 张截图使用隔离演示数据；发送消息、回答问题、连接 VS Code 通信桥等有外部副作用的流程只展示界面，没有连接真实会话或执行操作。

## 下载

- `CodexPixelWatchtower.exe`：Windows 单文件桌面程序。
- `CodexPixelWatchtower-Bridge-0.1.1.vsix`：可选 VS Code 本机通信桥。
- `SHA256SUMS.txt`：EXE 文件校验值。

## 验证与限制

- 63 项单元和 Tk 界面测试通过；Codex CLI 群协作集成测试使用隔离数据与本地模拟模型。
- EXE 已通过隔离 Codex 数据目录下的启动验证，默认窗口尺寸为 420×550。
- 只支持 Windows 10/11。状态依据本地日志推断，不提供精确任务完成百分比。
- 尚无代码签名证书；本项目未附开源许可证。
