# Kaggle 中文伴侣

一个开源的 **Kaggle 桌面客户端**，把比赛列表、赛题详情、排行榜、讨论区和提交流程装进一个干净的中文桌面窗口。

![截图占位](assets/screenshot-placeholder.png)

## 为什么做这个

Kaggle 网页端信息密度高、全英文，看比赛、读规则、找提交入口要在多个标签页之间跳。这个项目把这些高频操作聚合到一个桌面应用里：

- **比赛广场**：全部进行中的比赛，含奖金、截止时间、队伍数、类别筛选（精选赛/科研赛/练习赛/入门赛），标题与描述自动中文化
- **赛题详情中文化**：Overview / Evaluation / Data / Rules / FAQ 一键翻译成中文，本地缓存后秒开
- **排行榜**：公开榜 Top 50，得分高亮
- **我的提交**：历史提交状态、公开分/私有分一览
- **讨论区**：帖子标题中文化，点击跳转原帖
- **一键提交**：选文件、写说明、可选「等待评分完成」自动轮询公开分
- **数据下载**：比赛数据一键下载到本地

## v2 新增功能

- **Notebook 代码入口**：详情页新增「Notebook 代码」页签，浏览比赛公开 Notebook（点赞排序、可搜索），应用内直接阅读源码（.ipynb 自动整理为带 Cell 标记的可读文本，含输出摘要），一键跳转网页原帖
- **比赛截止提醒**：运行期间自动检查「我的比赛」，截止前 7/3/1 天各发一次 Windows 系统通知；侧边栏角标显示 7 天内截止数
- **下载异步化**：数据下载改后台任务 + 进度条轮询，大文件不再卡界面
- **原生文件对话框**：提交文件改用 Win32 原生「打开文件」对话框，获取真实绝对路径
- **稳健性加固**：多线程 HTTP 服务（阻塞请求不再卡死服务）· API 统一 3 次重试 · 单实例检测 · 前端请求超时兜底 · 日志落盘 `~/.kaggle_buddy/app.log` · 提交前二次确认

## 工作原理

```
┌──────────────┐   官方 API (kaggle.json token)   ┌──────────────┐
│   Kaggle     │ ◄─────────────────────────────── │              │
│              │   比赛列表/提交/榜单/文件         │  本地 HTTP    │
│  网页端内容   │ ◄── competition_list_pages ────── │  服务 (bottle)│
└──────────────┘   Overview/规则正文 (Markdown)    └──────┬───────┘
                                                          │ fetch
                     ┌────────────────────────┐            ▼
                     │ 翻译层（LLM 或术语表）  │     ┌──────────────┐
                     │ 分段缓存，只译新增变更   │ ◄── │ Edge App 窗口 │
                     └────────────────────────┘     └──────────────┘
```

- **数据层**：全部走 Kaggle 官方 API（你的 `~/.kaggle/kaggle.json` token），不爬网页
- **赛题正文**：官方 kaggle 库的 `competition_list_pages` 直接返回 Markdown/HTML 正文，无需逆向网页
- **翻译层**：优先 LLM（OpenAI 兼容接口，在应用「设置」页配置），无 LLM 时自动降级为 ML 术语表模式（leaderboard→排行榜、submission→提交等），翻译结果持久化缓存
- **窗口**：Edge `--app` 模式伪装桌面应用，不依赖 pywebview/WebView2 运行时

## 安装

```bash
# 1. Python 3.10+
pip install -r requirements.txt

# 2. 配置 Kaggle token（已有可跳过）
#    kaggle.com → 头像 → Settings → API → Create New Token
#    把下载的 kaggle.json 放到 C:\Users\<你>\.kaggle\kaggle.json

# 3. 运行
python main.py
```

启动后会自动打开一个独立的桌面窗口（Edge App 模式），关闭命令行进程即退出。

## 配置 LLM 翻译（可选）

应用内「设置」页填入任意 OpenAI 兼容接口：

| 字段 | 说明 | 示例 |
|---|---|---|
| API Base URL | OpenAI 兼容服务地址 | `https://api.openai.com/v1`、任意中转 |
| API Key | 对应密钥 | `sk-…` |
| 模型名 | 任意 chat 模型 | `gpt-4o-mini` |

配置后赛题正文整段中文化；不配置也能用，只是正文仅做术语替换。

## 使用边界（重要）

- 本工具仅调用 Kaggle **官方 API** 与官方 Python 库，无任何破解/绕过
- 提交比赛前需先在网页端加入该比赛并接受规则（Kaggle 平台限制）
- 请遵守 Kaggle 使用条款，账号限速由平台控制，工具内置缓存层尽量减少请求

## 目录结构

```
kaggle/
├── main.py              # 入口：bottle HTTP 服务 + Edge app 窗口
├── app/
│   ├── kaggle_backend.py # Kaggle 官方 API 封装 + 文件缓存
│   └── translator.py     # 翻译层（LLM / 术语表降级）+ 长文分段翻译
├── assets/
│   └── index.html        # 前端（原生 JS，深色主题，全中文）
├── requirements.txt
└── README.md
```

## Roadmap

- [ ] Notebook 入口（浏览/搜索公开 Notebook，一键 fork 到自己账号）
- [ ] 讨论区帖内正文阅读（当前仅标题+跳转）
- [ ] 比赛截止提醒（系统通知）
- [ ] 数据集（Datasets）页面
- [ ] macOS / Linux 支持（当前 Edge app 窗口为 Windows 路径，其余部分跨平台）

## License

MIT
