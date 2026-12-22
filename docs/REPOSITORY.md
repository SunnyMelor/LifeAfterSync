# GitHub 仓库与发布

## 当前状态

- 仓库：<https://github.com/SunnyMelor/LifeAfterSync>（已创建，默认分支 `main`）
- 本地远端：`origin` → `https://github.com/SunnyMelor/LifeAfterSync.git`
- 最新版本：**v1.8.0**（2026-12-22）
- 发布页：<https://github.com/SunnyMelor/LifeAfterSync/releases>
- 发行附件：`LifeAfterSync.exe`（约 12 MB，单文件、免安装 Python）。exe 被 `.gitignore` 排除，**不进入 Git 历史**，只作为 Release 附件下载。
- 源码、测试、文档和四个 GitHub 图标资源都在 `main` 分支。

## 首次克隆 / 本机远端

```powershell
git clone https://github.com/SunnyMelor/LifeAfterSync.git
# 或本机已经克隆/初始化过的目录：
git remote -v                 # 应显示 origin 指向 SunnyMelor/LifeAfterSync.git
git status --short --branch   # 应显示 ## main...origin/main
```

本机网络需要代理时，Git 的全局配置里已有 `http.proxy = http://127.0.0.1:7897`（只影响本机，不写进仓库）。
如果换机器/不需要代理，可以 `git config --unset http.proxy`；要临时设置：

```powershell
$env:HTTPS_PROXY = "http://127.0.0.1:7897"
git push
```

登录凭据由 Windows 凭据管理器（Git Credential Manager）保存，**不要把 GitHub 密码、PAT 写入任何仓库文件**。

## 日常修改 / 发布流程

```powershell
# 1. 修改并跑测试
python -m unittest discover -s tests -v

# 2. 提交（不要把 exe、build、dist、settings.json、日志加进去）
git status --short
git add <改动的文件...>
git commit -m "fix(ui): 一句话说明改了什么"

# 3. 推送
git push origin main

# 4. 主要版本才重新打包 exe
powershell -NoProfile -ExecutionPolicy Bypass -File tools\build_exe.ps1
```

`tools/build_exe.ps1` 会：

1. 用 `tools/make_icon.py` 重新生成 `assets/app.ico`；
2. 运行 PyInstaller：`--onefile --windowed --uac-admin --icon assets\app.ico --add-data assets;assets`；
3. 把 `dist\LifeAfterSync.exe` 复制到根目录 `LifeAfterSync.exe`。

新 exe 的 manifest 必须包含：

```xml
<requestedExecutionLevel level="requireAdministrator" uiAccess="false"/>
```

**打包前先关掉正在运行的旧 `LifeAfterSync.exe`**，否则最后一步 `Copy-Item` 会因文件占用失败（PyInstaller 的 `dist` 仍会成功生成；关闭旧实例后重跑或手动复制即可）。

## 发布 Release

网页方式：仓库右侧 **Releases → Draft a new release**，Tag 填 `v1.8.0`，标题 `v1.8.0`，把根目录 `LifeAfterSync.exe` 拖入附件区域，正文可复制 `docs/v1.8-theme-admin-2026-12-22.md`。

装有 GitHub CLI 且已登录时：

```powershell
gh release create v1.8.0 .\LifeAfterSync.exe `
  --title "v1.8.0" `
  --notes-file docs\v1.8-theme-admin-2026-12-22.md
```

用户下载 exe 后第一次打开：Windows UAC 请求管理员权限（点“是”）；如果是首次使用本程序，还会看到 **一次** 5 秒风险告知，同意后写入 `risk_ack_version: 1`，之后启动不再弹。Windows SmartScreen 对已下载的未签名 exe 可能按系统策略提示，这是系统提示，本程序不绕过。

## 仓库结构备注

- `lifeafter_sync/`：主程序源码（UI、捕获、投递、限速、窗口识别等）
- `tests/`：unittest 测试，v1.8 共 77 项
- `assets/`：应用图标、GitHub 深/浅与 hover 图标及源图
- `docs/`：版本记录、界面预览（浅/深）和本说明
- `tools/`：打包与图标生成脚本
- `LifeAfterSync.exe`：`.gitignore` 忽略，只随 Release 附件发布

## 写入仓库的版本记录

- [v1.8.0：管理员启动、日夜双主题与 GitHub 图标链接](v1.8-theme-admin-2026-12-22.md)
- [v1.7.0：渲染保活、首次风险提示与 GitHub 链接](v1.7-render-risk-2026-12-22.md)
- [v1.6.0：一键全选副窗](v1.6-select-all-2026-12-21.md)
- [v1.5.0：界面精简与弹窗化](v1.5-ui-redesign-2026-12-21.md)
- [v1.4.0：黑框二次处理、12 副窗](v1.4-update-2026-12-21.md)
- [v1.3.0：界面重绘与修饰键辅助](v1.3-optimization-2026-12-21.md)
- [实机测试记录](live-test-2026-12-20.md)
