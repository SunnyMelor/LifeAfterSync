# 把本地仓库发布到 GitHub（状态与操作步骤）

## 当前状态

- 本地 Git 仓库已经在项目根目录初始化（分支 `main`）。
- 已有提交：
  - `db7c0aa` chore: import v1.6.0 baseline before render and risk-gate changes
  - `1bce229` fix(ui): isolate input hooks and keep window painted; add first-run risk gate and GitHub link
  - 后续文档/版本提交见 `git log --oneline`。
- `.gitignore` 排除了 `LifeAfterSync.exe`、`build/`、`dist/`、`__pycache__/`、调试截图等。**exe 不进入 Git 历史**，发布时附在 GitHub Releases（见下）。
- 还没有 `origin` 远端仓库，也没有推送过。GitHub 个人主页 `https://github.com/SunnyMelor` 可访问（本轮通过代理 `http://127.0.0.1:7897` 验证 HTTP 200）。
- 本机 `gh`（GitHub CLI）未安装，GitHub API 经代理返回 403，因此没有自动创建仓库/推送，需要你登录 GitHub 后按下面任一种方式创建。

> 网络：本轮按你的要求在需要联网的检查中使用 `http://127.0.0.1:7897`。以下 Git 代理只配置在这个仓库（`--local`），不影响其它 Git 仓库；如果直连正常可以不加 `git config http.proxy ...`。不要把 GitHub 登录密码或 PAT 写进仓库文件。

## 推荐仓库名

`SunnyMelor/LifeAfterSync`（公开或私有由你决定；仓库里只有源码和文档，不含游戏文件或账号信息）。

## 方式 A：网页创建 + Git 推送（不用安装 gh）

1. 浏览器打开 <https://github.com/new> 并登录 `SunnyMelor`。
2. **Repository name** 填 `LifeAfterSync`。
3. 选择 Public 或 Private。
4. **不要**勾选 “Add a README file”“Add .gitignore”“Choose a license”（本地已有）。
5. 点 **Create repository**。
6. 在项目根目录（`C:\Users\Melor\Desktop\同步器`）的 PowerShell 里执行：

   ```powershell
   git remote add origin https://github.com/SunnyMelor/LifeAfterSync.git
   git config http.proxy http://127.0.0.1:7897
   git push -u origin main
   ```

   首次 push 会弹出 Git Credential Manager 登录窗口；用浏览器完成 GitHub 登录（或创建 Fine-grained personal access token，仅授权该仓库的 Contents: Read and write，把它填到密码提示中）。推送成功后本机凭据由 Windows 凭据管理器保存，token 不写进项目。
7. 检查分支与提交：`git log --oneline`、`git remote -v`、`git status`。
8. 如果代理不通：确认 7897 端口有代理程序监听；可改用环境变量只影响当前终端：

   ```powershell
   $env:HTTPS_PROXY = "http://127.0.0.1:7897"
   git push -u origin main
   ```

   之后撤销仓库级代理：`git config --unset http.proxy`。

## 方式 B：安装 GitHub CLI 后一条命令创建

```powershell
winget install --id GitHub.cli -e
gh auth login            # 选 GitHub.com，浏览器登录
$env:HTTPS_PROXY = "http://127.0.0.1:7897"
gh repo create SunnyMelor/LifeAfterSync --public --source . --remote origin --push
```

若你不是仓库管理员/组织名不同，把 `SunnyMelor` 换成实际账号或组织。`gh` 在未登录或系统代理不可用时也可能失败，可回到方式 A。

## 以后发布新版本（Releases）

`LifeAfterSync.exe` 是 PyInstaller 打包的约 12 MB 文件，每次修改都会变。用 Release 附件发布，不提交进 Git：

```powershell
# 已登录 gh 的情况下
gh release create v1.7.0 .\LifeAfterSync.exe --title "v1.7.0" --notes-file docs\v1.7-render-risk-2026-12-22.md
```

或在网页仓库右侧 **Releases → Draft a new release**，Tag 填 `v1.7.0`，把 `LifeAfterSync.exe` 拖进附件区域，正文可复制 `docs` 里的版本记录。收到 exe 的用户第一次打开会看到至少停留 5 秒的风险提示。

## 以后的日常提交流程

每次修改都要提交（本项目约定）：

```powershell
git status --short
git add <改动的文件...>        # 注意不要把 settings.json / 日志 / exe 加进去
git commit -m "fix(ui): 一句话说明改了什么"
git push                      # 远端已经配置好之后，每次提交后推送
```

未配置远端之前只需要 commit；推送前用 `git log --oneline -5` 确认。任何一个新改动建议单独 commit，别等很多修改混在一起。

## 仓库地址写在哪

主界面左下角的 GitHub 链接来自 `lifeafter_sync/ui.py` 的 `GITHUB_URL = "https://github.com/SunnyMelor"`。你要求的地址是个人主页；等仓库创建好后，如果希望底部直接显示仓库，改为：

```python
GITHUB_URL = "https://github.com/SunnyMelor/LifeAfterSync"
```

然后提交并重新打包。

