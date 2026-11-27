# Codex 像素哨塔

![Codex 像素哨塔：Windows 本机会话看板](release_materials/github-cover.png)

Windows 桌面像素风 Codex 会话看板。可在 [Releases](../../releases/latest) 下载单文件 EXE；[功能说明逐项列出所有功能并为每项配运行截图](docs/功能说明.md)，安装及构建详见[部署说明](docs/部署与发布.md)。[宣传文案和隔离演示截图](release_materials/中文宣传文案.md)均使用合成消息，不含真实聊天。

**[下载 Windows EXE](https://github.com/Steven595/codex-pixel-watchtower/releases/latest) · [查看全部 72 项功能与逐项截图](docs/功能说明.md)**

## 界面预览

以下精选四张真实运行截图用于快速预览。截图采用隔离演示数据，没有连接 Codex、发送消息或启动 VS Code；点击图片可查看原尺寸。全部 45 张截图及其功能映射见[完整功能截图目录](release_materials/screenshots/full-feature-catalog/功能截图索引.md)。

| 会话首页 | 内嵌单聊 |
|---|---|
| [![会话首页：筛选、状态、提醒和 64px 像素头像](release_materials/screenshots/full-feature-catalog/01-home-overview.png)](release_materials/screenshots/full-feature-catalog/01-home-overview.png) | [![内嵌单聊：历史消息、草稿及字体缩放](release_materials/screenshots/full-feature-catalog/10-single-chat-view.png)](release_materials/screenshots/full-feature-catalog/10-single-chat-view.png) |

| 项目组协作侧栏 | 模拟像素办公室 |
|---|---|
| [![项目组协作侧栏：成员头像、消息和任务状态](release_materials/screenshots/full-feature-catalog/18-project-sidebar.png)](release_materials/screenshots/full-feature-catalog/18-project-sidebar.png) | [![模拟像素办公室：工位、会议室和成员活动](release_materials/screenshots/full-feature-catalog/32-office-layout.png)](release_materials/screenshots/full-feature-catalog/32-office-layout.png) |

### 功能一览

- **会话首页：**按活跃时间或最新 N 条筛选，查看运行状态、执行计划和阻塞式提问提醒；支持固定、屏蔽和恢复会话。
- **像素头像：**每个聊天稳定分配卡通头像，按忙碌／空闲状态显示动画；首页头像为 64×64，卡片保持默认尺寸。
- **内嵌聊天：**查看消息记录、保存草稿、发送文本并回答支持的问题；聊天和项目组文字支持 `Ctrl+滚轮` 缩放。
- **项目组协作：**在主窗口右侧侧栏选择成员、分工和汇总；显示成员头像，支持停止及收起侧栏。
- **Token 用量：**展示本地日志统计的滚动 Token/s 和当日用量；数据受日志写入时序影响。
- **模拟办公室：**浏览工位、会议室、天气和成员动画；办公室中的活动是视觉模拟，不代表 Agent 的真实行为。

各功能的说明、对应截图和验证边界见[完整功能说明与截图索引](docs/功能说明.md)。

一个 Minecraft 风格的 Windows 悬浮窗，用来同时看几条 Codex 聊天在做什么。普通使用者可下载 GitHub Release 中的 `CodexPixelWatchtower.exe`，无需单独安装 Python；也可用 Python 3.10+ 运行源码：安装时需包含 Tkinter，无需第三方包。双击 `启动哨塔.cmd` 启动源码版。

## 下载与部署

完整的 EXE 安装、VS Code 通信桥、源码运行及发布步骤见[部署与发布说明](docs/部署与发布.md)。

### 直接运行 Windows EXE

1. 从 GitHub Releases 下载 `CodexPixelWatchtower.exe`。如需从哨塔直接向 VS Code 已打开的原会话发送消息，另外下载 `CodexPixelWatchtower-Bridge-0.1.1.vsix` 并按下方步骤安装通信桥。
2. 首次运行 Windows SmartScreen 可能提示未知发布者；本项目当前没有代码签名证书。只有确认 EXE 来自本项目发布页并核验 `SHA256SUMS.txt` 后再运行。
3. 双击 EXE。默认只读取当前 Windows 账户的 `%USERPROFILE%\\.codex`；不会随 EXE 打包聊天、Codex 登录令牌或个人设置。
4. EXE 设置和头像分配保存在 `%LOCALAPPDATA%\\CodexPixelWatchtower`。替换或删除 EXE 不会删除该目录。

若使用不同的 Codex 数据目录，在 PowerShell 中运行：

```powershell
& ".\\CodexPixelWatchtower.exe" --codex-home "D:\\CodexData"
```

双击源码目录的 `启动哨塔.cmd` 不需要 PyInstaller。开发者使用 `build-release.ps1` 构建 EXE；构建机需 Python 3.10+、Tkinter 和 PyInstaller 6.x。命令 `python -m unittest -v` 运行本地回归测试。完整 Codex 集成测试使用临时数据和本地模拟服务：`python check_group_integration.py`。

### VS Code 通信桥（可选）

通信桥只用于从哨塔向 VS Code 已加载的原 Codex 会话发送消息。安装 VS Code 后，在 PowerShell 执行：

```powershell
code --install-extension .\\CodexPixelWatchtower-Bridge-0.1.1.vsix
```

重新加载 VS Code。桥接令牌保存在当前用户本地设置目录，监听地址限于 `127.0.0.1`；不要公开或复制令牌文件。卸载可执行 `code --uninstall-extension local-watchtower.codex-pixel-bridge`。未被其他客户端占用的会话可用 Codex App Server 发送；App Server 和 Codex CLI 由用户自行安装登录，发布包不包含它们。

### GitHub 构建与发布

从仓库根目录运行：

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\\build-release.ps1
```

产物位于 `release/artifacts/`：单文件 GUI EXE、可选 VS Code VSIX 和 EXE SHA-256 清单。每次发布都应通过 `python -m unittest -v`、`python check_group_integration.py`、EXE 的隔离启动检查，再把 EXE、VSIX、清单上传到 GitHub Release。请勿上传 `%USERPROFILE%\\.codex`、`%LOCALAPPDATA%\\CodexPixelWatchtower`、`.env`、桥接令牌、真实聊天截图或本地备份。当前没有代码签名；发布标签不代表已通过 Microsoft SmartScreen 验证。

- 顶部可以拖动，拖动窗口四边或四角可以调整大小，右下角有像素拉伸手柄。主窗口最小 380×360，聊天内容和列表会自动适配；折叠后再展开会恢复原尺寸。窗口位置、尺寸、置顶状态和筛选会自动记住。新建与改名窗口也支持拉伸。
- 点击列表顶部「+ 新建聊天」（或 Ctrl+N），可填写聊天名称、选择本地工作目录和第一条消息，点「创建并发送」即可开始。名称可留空，让 Codex 自动生成。工作目录会记住；创建失败会保留填写内容。
- 已有会话可右键选择「修改聊天名称」，或在聊天页点击顶部「改名」。名称最多 120 字符，直接保存到 Codex，会同步更新首页、固定和屏蔽名单，重启后仍有效。改名不发送模型消息，也不接管正在运行的会话。
- 可筛选最近 1 小时、3 小时、6 小时、3 天内有活动的聊天，也可以选「最新 N 条」并设置 1–200。列表始终按最近活动排列；归档和子代理会话不占列表。输入 N 后按 Enter 生效。
- 点击会话卡片的「屏蔽」，或右键选择「屏蔽此聊天」，可以从列表隐藏这条会话。底栏「屏蔽名单」中点击「恢复」即可取消；名单显示全部已屏蔽会话，不受时间筛选限制。屏蔽设置重启后仍保留，只影响哨塔的显示，不删除、归档或停止 Codex 聊天。最新 N 条会从未屏蔽会话中选取。
- 点击聊天左侧的像素图钉，可固定到首页顶部；金色表示已固定，再点一次取消。固定聊天不受时间筛选影响，也不占「最新 N 条」名额，重启后仍保留。右键菜单也可固定/取消固定。屏蔽已固定的聊天会同时取消固定；在屏蔽名单中固定聊天则会恢复显示。
- 状态显示的是**最新一轮**任务的运行、结束、中断或失败。如果能读到计划，也会显示已完成步数和当前步骤。如果日志没有收尾且无法确认还在运行，会显示「状态待确认」。只有日志提供了未结束的交互请求时，才显示等待回复或审批。
- Codex 弹出中断式问题、暂停执行等待你回答时，首页该聊天标题前会出现红底白色「!」，并标注「等你回答」；点击感叹号可打开这条聊天。只对阻塞式输入请求提醒；异步提问、普通消息、寒暄和问号都不触发。提交答案、请求解决或回合结束后自动清除，单纯打开/查看聊天不会清除。VS Code 中运行的聊天也会从本地日志同步提醒。
- 顶部显示全部会话的 Token 用量，每条卡片和聊天页显示各自用量：每 0.5 秒独立采样一次，`token/s` = 最近 10 秒日志新报告的 token 数 ÷ 10（滚动平均）；「今日」从北京时间零点累计。口径是 Codex 报告的输入加输出总量，包含缓存输入，推理输出不会重复相加；它不是计费金额。统计包含本机日志中的已屏蔽、已归档和子代理会话，不随当前列表筛选改变。只统计实际存在的本地日志；没有记录时显示「暂无 token 用量记录」。
- 点击聊天标题或状态可将对应的 VS Code 工作区提到前台，并打开指定会话。VS Code 提示是否打开链接时，点「打开」。
- 点击卡片右侧「聊天」，可在哨塔里查看近期消息、向同一会话发送文字，并看流式回复。点击「发送」或按 `Ctrl+Enter` 发送；普通 Enter 换行。可停止从哨塔发起的回合，或回答 Codex 发出的文字/选项问题。
- 未被占用的会话使用 Codex App Server 发送；VS Code 已打开的会话通过本机通信桥，直接复用原 Codex 连接和会话 ID 发送。VS Code 可以在后台，聊天不必显示在侧栏；不会操作原输入框或改动其中的草稿。原任务尚未结束时，会保留小窗草稿并提示稍后发送。其他客户端占用时，请回原客户端回复。需要审批的操作请在 VS Code 执行；输入框目前只支持文字。

监控默认每约两秒只读 `CODEX_HOME`（未设置时为 `%USERPROFILE%\.codex`）中的会话索引、回合状态和日志。只有点发送时，才由 Codex 自己续接并写入原会话。哨塔不读取登录凭证。设置保存在 `%LOCALAPPDATA%\CodexPixelWatchtower\settings.json`。共享同一个数据目录的 Codex 客户端可以一起监控；其他电脑、独立目录和只在云端的聊天不在默认范围内。

Token 统计首次从本地日志回填，之后只读取新增部分。缓存位于同一设置目录的 `token-usage-v1-*.sqlite`，只保存用量数值和日志位置，不保存消息正文。重复累计事件和相同会话的归档副本不重复计算，重启后可继续累计；Codex 的用量可能按批次落盘，token/s 因此会出现峰值和零值，并不等于模型逐 token 的生成速度。首次回填或单次读取超过 0.5 秒时，不会重叠启动采样任务，完成后在下一个采样时刻继续。

如果 Codex 使用另一个数据目录：

```powershell
python .\app.py --codex-home 'D:\path\to\codex_home'
```

如需检查当前目录能否读到会话，执行 `python .\app.py --check`，它只输出汇总数量。运行测试可用 `python -m unittest -v`。

本机通信桥以独立 VS Code 扩展 `local-watchtower.codex-pixel-bridge` 安装，源码在 `vscode_bridge`。执行 `python install_bridge.py` 可重新打包安装。它只在本机回环地址监听，使用当前用户目录中的随机令牌；不修改官方 Codex 扩展文件。VS Code 需要保持运行。桥接适配了本机当前 Codex 扩展的 stdio 连接，官方扩展更新后若连接发现方式变化，需要更新适配。

完整发送链路可用 `python check_bridge_integration.py` 检查：临时 Codex 目录、本地模拟模型、真实 CLI、同一连接收发以及写回原会话。不会向你的现有聊天或外部模型发测试消息。通信桥本身的检查用 `node vscode_bridge/test_transport.js`。

如需指定特定的 Codex CLI，可设置 `CODEX_PIXEL_CLI` 为 `codex.exe` 的完整路径。恢复旧版时，先关闭哨塔，再将 `backups` 下的旧版 ZIP 解压到独立目录，双击其中的启动脚本。

## 会话头像与动画

新建聊天自动从 44 个 Minecraft 风格的卡通角色中分配头像；已有会话也会自动补齐。头像以会话 ID 绑定，改名、筛选和重启后保持一致，44 个角色全部使用后才均衡复用。不同 Codex 数据目录各自保存分配记录，位于设置目录的 `avatars-*.json`。

首页卡片、单聊标题、项目组成员栏和成员发言显示同一角色。每个角色有空闲／工作两套动画，4 帧、每帧 220 ms，以共享计时器切换；项目组按成员实际派发状态显示忙碌，整组运行时不会把所有成员一并标成工作。消息按会话 ID 对应头像，同名成员也不会串位。历史记录缺少 ID 时仅在名称唯一的情况下补显头像。素材来源和预览见 `assets/avatar_animations/README.md`、`preview.html`。

首页头像以 64×64 显示，卡片保持原有 86 像素高度、92 像素行距，默认悬浮窗仍为 420×550。单聊与群聊正文、输入框均支持 `Ctrl + 滚轮` 调整字号（8–28），向上放大、向下缩小，重启保留字号；普通滚轮仍用于滚动。

头像集成验证：`python -m unittest test_avatars -v`，覆盖分配持久化、44 个角色首次不重复、数据目录隔离、同名成员、动画切换、最小窗口的发送按钮及销毁时计时器清理。侧栏及字号交互验证：`python -m unittest test_sidebar_zoom -v`。

## 临时项目组

首页按住 Ctrl 点击聊天卡片，多选 Agent（再次 Ctrl 点击可取消），选中行会高亮；在已选卡片上右键点击「添加项目组」，填写项目组名称、选择项目位置（已有工作目录），即可创建。项目位置会显示在群聊中，并随任务传给成员；成员仍保留原会话历史。右键未选卡片会改为选择该卡片，筛选后隐藏的卡片会取消选择。

也可点击「+ 建立项目组」，输入组名，按 Ctrl / Shift 多选已有聊天 Agent。可以搜索名称、工作目录或会话 ID，并选择其中一位作为协调者。群聊在主窗口右侧展开，拖动中间分隔条可调整两侧宽度，点击「收起 ›」恢复单栏；不弹出独立群聊窗口。点击「建立项目组」后，在群聊中输入共同任务，点击「发送群任务」或按 Ctrl+Enter。

- 成员继续使用各自的原会话、历史和工作目录；建组本身不会新建 Codex 聊天或发送模型请求。默认成员列表包含本地未归档会话，不受首页时间筛选限制。
- 协调者先制定分工；每位成员至少获得一次处理机会。成员可以通过明确的组内转交消息互相提问、分配任务和反馈结果，最后由协调者汇总。群里显示用户指令、成员回复、转交记录和执行状态。没有按格式转交的回复仍会共享给后续成员。
- 当前使用串行队列：一位成员完成后才派发下一条，以减少共享工程的同时写入冲突。不同工作目录仍是不同目录，工具不会自动复制文件。群消息会作为真实用户消息写入对应的原 Codex 会话，并消耗模型用量。
- 「最多回合」包含分工、成员处理、追加交流和最终汇总，至少为成员数 + 1。到达上限后会明确记录未执行的转交，再进行汇总；不会把达到次数上限描述为任务成功。所有项目组均可同时启动，各组独立派发、停止和汇总。多个组共用一个聊天 Agent 时，只在该 Agent 的回合上按先到先服务排队，界面显示等待状态，轮到后自动继续；不同 Agent 可同时执行。取消一个组的排队不会影响其他组。同一组内部仍按任务转交顺序执行。共享 Agent 仍使用同一份原会话历史，群聊记录分别保存。运行期间不能从哨塔单聊向该组成员插入新任务。
- 点击「停止协作」停止后续派发。哨塔自己启动的 App Server 回合会尝试中断；已发送到 VS Code 原连接的回合可能继续，可在原会话停止。收起群聊侧栏不会停止协作，并保留草稿；关闭整个哨塔会询问并停止后续派发。
- 成员忙碌、发送结果不明、连接断开或回合失败时会停止本次群协作并保留记录，不会自动重发。需要审批或回答问题时，请在原聊天处理。每个成员回合最长等待 30 分钟，超时后停止自动交流。
- VS Code 已加载的会话使用现有本机通信桥；未被客户端占用的会话通过 App Server 续接。同一会话被桌面版等其他客户端占用时，当前发送链路会提示无法发送，不会接管它。
- 「项目组 / 群聊」可重新打开已有项目组、修改组名或解散。组名、成员和群消息按 Codex 数据目录分别保存于设置目录的 `project-groups-*.json`。重启会恢复记录，但不会自动续发未完成任务。解散只删除本地群记录，不删除原会话。

实现参考了 `abnegate/magents` 的已有会话定向通信思路，以及共享邮箱的消息路由方式；本项目复用已有的 App Server 和 VS Code 通信桥，无需另装 GitHub 项目或修改 Codex 扩展。组内路由仅允许目标为本组成员 UUID，并对重复转交和总回合数作限制。

项目组测试：`python -m unittest test_project_groups -v`。真实收发集成验证：`python check_group_integration.py`；它创建临时 Codex 数据目录，使用本地模拟模型，验证旧会话历史、通信桥投递、组员反馈和最终汇总，不向现有聊天或外部模型发测试任务。
