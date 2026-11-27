# Codex 像素哨塔 v1.0.0

首个 Windows 发布版：Minecraft 像素风桌面悬浮会话看板，提供本机会话筛选与状态、Token 用量、内嵌单聊、64×64 动态像素头像、右侧项目组协作侧栏和模拟像素办公室。

## 发布文件

- CodexPixelWatchtower.exe：PyInstaller 单文件 Windows GUI 应用（约 13 MB）。
- CodexPixelWatchtower-Bridge-0.1.1.vsix：可选 VS Code 本机通信桥。
- SHA256SUMS.txt：EXE SHA-256。

## 安装与要求

日常运行 EXE 不需 Python；需要当前 Windows 用户已配置 Codex 本地数据。VS Code 已加载的会话从哨塔发送消息需要额外安装 VSIX 并保持 VS Code 运行。尚无代码签名证书。

## 验证

- 63 项单元和 Tk 界面测试通过。
- Codex CLI 群协作集成测试通过：隔离临时会话、本地模拟模型，不触达用户会话。
- 发布 EXE 的 --check 和实际窗口启动均在隔离 Codex 数据目录验证通过；启动窗口为 420×550 像素，截图见 release_materials/screenshots/05-exe-smoke.png。

## 重要限制

只支持 Windows 10/11。状态依据本地日志推断，不提供精确任务完成百分比。新建聊天或发送消息会真实调用 Codex 并消耗模型用量。项目未附开源许可证，也未签名。


功能说明补充：逐项功能清单、45 张隔离运行截图，以及一对一对应的 72 项截图索引，见 `docs/功能说明.md`。
