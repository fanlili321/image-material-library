# PPT历史配图库（图片素材库）

给 PPT 团队用的历史配图检索工具：输入模糊关键词（如"熊市底部无法预测""牛熊信号板"），找到公募直播、私募/高净值直播、对外演讲 PPT 里出现过的页面，并显示出现在哪一期、第几页。

仓库里有两部分：

| 目录 | 内容 |
|---|---|
| `app/` | 检索网页和全部维护脚本（飞书同步、文字识别、分类、索引） |
| `SKILL.md`、`scripts/`、`references/` | 给 Claude Code / Codex 用的检索技能，让 AI 帮你查图 |

**页图（约 9G）和数据库 `library.db` 不在仓库里**，每个人在自己电脑上生成，不要提交到仓库（`app/.gitignore` 已排除）。

---

## 一、第一次安装（Mac，约 1 小时，主要是下载页图）

### 1. 准备工具

```bash
# Homebrew 没装的先装：https://brew.sh
brew install python tesseract tesseract-lang git
npm install -g @larksuite/cli        # 飞书命令行工具 lark-cli
lark-cli auth login                  # 用自己的飞书账号登录
```

飞书账号需要能打开下面三个共享文件夹（打不开的找范丽丽开权限）：

- 公募直播：已直播ppt
- 私募直播：02-私募直播ppt
- 对外演讲：02-03公募-钉大对外演讲PPT

### 2. 下载代码、安装依赖

```bash
cd ~/Desktop
git clone https://github.com/fanlili321/image-material-library.git
cd image-material-library/app
python3 -m pip install -r requirements.txt
```

### 3. 拿到数据库

找范丽丽要最新的 `library.db`（约 35M，里面是已经识别好的页面文字和分类），放进 `app/` 文件夹。

> 拿不到也能用，只是要从零识别一万多页的文字，需要好几个小时（见第三节）。

### 4. 下载页图

```bash
cd ~/Desktop/image-material-library/app
FEISHU_SYNC_WORKERS=8 python3 sync_feishu_shared.py
python3 inventory.py
```

第一次会从三个飞书文件夹下载全部页图（约 9G），时间取决于网速。中途断了重新跑同一条命令即可，已下载的不会重复下载。

### 5. 打开检索网页

```bash
cd ~/Desktop/image-material-library/app
python3 app.py
```

浏览器打开 <http://127.0.0.1:5001>，输入关键词搜索。多个关键词用空格隔开，会同时满足。用完在终端按 `Ctrl+C` 关闭。

---

## 二、日常使用

- **搜图**：每次用时运行 `python3 app.py`，打开 <http://127.0.0.1:5001>。
- **让 AI 帮你查**：把本仓库放进 Claude Code / Codex 的技能目录（或在项目里引用 `SKILL.md`），直接问"熊市底部无法预测最新版在哪一期"。
- **结果里的"出现于"**：同一页可能在多期 PPT 里重复出现，优先用期数最新的那一版。

## 三、每周更新（拉取新一期 PPT）

在 `app/` 目录下依次运行：

```bash
RUN_STARTED_AT="$(date '+%Y-%m-%d %H:%M:%S')"
FEISHU_SYNC_WORKERS=8 python3 sync_feishu_shared.py   # 下载新增/修改的页图
python3 inventory.py                                    # 入库
python3 ocr_new_items.py --since "$RUN_STARTED_AT"      # 识别本次新增页面文字
python3 ocr_search_index.py --limit 5000 --workers 4    # 补识别所有还没文字的页面，输出 remaining 应为 0
python3 search_index.py                                 # 重建搜索索引
python3 page_taxonomy.py                                # 重新分类
```

没有拿范丽丽的数据库、从零开始的，跑完第一节第 4 步后，也用 `ocr_search_index.py --limit 20000 --workers 4` 一次性补识别，再跑 `search_index.py` 和 `page_taxonomy.py`。

## 四、常见问题

- **提示找不到 lark-cli**：确认 `lark-cli --version` 能运行；装在别处的，设置 `export LARK_CLI=/你的路径/lark-cli`。
- **提示 tesseract unavailable**：`brew install tesseract tesseract-lang`，装完 `tesseract --list-langs` 里要有 `chi_sim`。
- **网页打不开**：确认运行 `python3 app.py` 的终端窗口没关；端口 5001 被占用时先关掉之前开的那个。
- **想把素材库放在别的文件夹**：把整个 `app/` 文件夹挪过去即可，程序按自身所在位置找图片和数据库；AI 技能里用环境变量 `IMAGE_MATERIAL_LIBRARY=新路径` 指过去。

## 注意

- 不要把 `library.db`、页图、`backups/` 等提交到仓库：这是公开仓库，里面是内部 PPT 内容。
- 不要运行 `sync_zsxq_academy.py`：螺丝钉学院内容已退出本库。
- 不要永久删除源图片；批量改数据库前先备份 `library.db`。
- `analyze_*`、`patch_*`、`batch_import.py`、`download_and_analyze.py` 等是建库时的一次性脚本，日常不需要运行。
