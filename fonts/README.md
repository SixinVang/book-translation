# fonts/

**本目录不随仓库分发字体文件**（`fonts/*.ttf` 已 gitignore）。

## 原因（许可）

- **PingFang SC（苹方-简）** 与 **Kaiti SC（楷体-简）** 是 Apple 系统自带字体（PingFang 由 Apple 委托
  DynaComware 开发），属于 Apple 的专有字体，不是开源字体。Apple 的 macOS 软件许可允许在 Apple 设备上
  使用这些字体创建/显示/打印内容（含个人与商业用途），但**禁止复制、再分发字体文件给非 Apple 硬件使用**，
  也禁止在网页/服务器内嵌字体文件。把从 `.ttc` 抽出的 `.ttf` 提交到公开仓库属于再分发，**未获 Apple 授权
  不可行**（Kaiti SC 同理）。
- 因此在开源仓库里只能保留「提取脚本 + 获取说明」，不能附带字体二进制。

## 在本机获取（macOS 用户）

字体文件只放在本地（gitignored），由 `prepare-env` 检查是否存在：

```bash
python3 skills/prepare-env/scripts/extract_fonts.py --write
```

脚本从本机 macOS 的 `PingFang.ttc` / `Kaiti.ttc` 提取苹方 SC 的 Regular/Medium/Semibold（face 3/7/11）
与楷体 SC 的 Regular/Bold（face 0/3），并改写 CFF 名称避免 `PingFangHK-*`。Python 依赖用 `uv` 管理。

## 非 macOS（或希望采用开源字体）

改用 **思源黑体 / 思源宋体**（Adobe Source Han 与 Google Noto CJK 是同一套字体，SIL OFL 1.1）：

- 正文与加粗：**思源黑体 Simplified Chinese**（`SourceHanSansSC-Regular.otf` / `-Bold.otf`，
  或 `NotoSansCJKsc-Regular.otf` / `-Bold.otf`）；
- 中文强调（原楷体 `\zhit` 位置）：**思源宋体 Simplified Chinese**
  （`SourceHanSerifSC-Regular.otf` / `-Bold.otf`，或 `NotoSerifCJKsc-Regular.otf` / `-Bold.otf`）；
- 下载：Adobe Fonts GitHub releases（`adobe-fonts/source-han-sans`、`adobe-fonts/source-han-serif`）
  或 Google Noto CJK（`notofonts/noto-cjk`）。
- 把字体放到 `fonts/`（已 gitignored），然后修改 `skills/latex-relayout/templates/preamble.tex`：

```latex
\setmainfont{SourceHanSansSC-Regular.otf}[Path=FONTDIR/,
  BoldFont=SourceHanSansSC-Bold.otf,
  ItalicFont=SourceHanSerifSC-Regular.otf, ItalicFeatures={FakeSlant=0.18}]
\setCJKmainfont{SourceHanSansSC-Regular.otf}[Path=FONTDIR/,
  BoldFont=SourceHanSansSC-Bold.otf,
  ItalicFont=SourceHanSerifSC-Regular.otf,
  BoldItalicFont=SourceHanSerifSC-Bold.otf]
\setCJKsansfont{SourceHanSansSC-Regular.otf}[Path=FONTDIR/, BoldFont=SourceHanSansSC-Bold.otf]
\newCJKfontfamily\kaifamily{SourceHanSerifSC-Regular.otf}[Path=FONTDIR/,Scale=1.0,FakeBold=0.30]
```

- 代码/等宽可用 **JetBrains Mono** 或系统等宽字体；数学用 TeX 自带 Computer Modern / Latin Modern。
- 相应把 `skills/latex-relayout/STYLE_GUIDE.md` 的字体表改为上述字体（样式契约以 STYLE_GUIDE 为准）。
