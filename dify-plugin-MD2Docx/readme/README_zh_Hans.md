# md2docx — Markdown 转 Word（Dify 插件）

[![Dify](https://img.shields.io/badge/Dify-Plugin-1c64f2?logo=dify)](https://marketplace.dify.ai/plugin/alexmultiagent/md2docx)
[![VS Code](https://img.shields.io/badge/VS%20Code-Extension-007ACC?logo=visualstudiocode)](https://marketplace.visualstudio.com/items?itemName=alexmultiagent.mdocx-converter)

在 Dify 工作流中将 Markdown 转为精美的 Word 文档。内置中英文模板、Mermaid 图表渲染、字体/行距/边距精细控制。无需 API 密钥。

[English docs](https://github.com/AlexMultiAgent/mdocx-converter/blob/main/dify-plugin-MD2Docx/README.md) | [Marketplace](https://marketplace.dify.ai/plugin/alexmultiagent/md2docx)

## 工具列表

| 工具 | 参数数 | 用途 |
|------|--------|------|
| **Markdown to DOCX** | 6 | 日常转换——选样式预设即可 |
| **Markdown to DOCX (Advanced)** | 19 | 完整控制字体、字号、边距 |
| **Mermaid to Image** | 2 | 独立渲染 Mermaid 图表为 PNG |

## 安装

### 从 Dify Marketplace

1. 进入 Dify 工作区 → **插件** → **Marketplace**
2. 搜索 **md2docx**
3. 点击 **安装**

### 从本地 `.difypkg`

```bash
python scripts/package.py --output MD2Docx.difypkg
# 在 Dify: 插件 → 本地 → 上传 → 选择生成的 .difypkg
```

依赖 `pypandoc-binary`，pip 安装时自带 Pandoc 二进制，运行时无需从 GitHub 下载。

## 功能

- **6 种样式预设**，内置 10 个中英文参考模板：`technical`（技术文档）、`business`（商业报告）、`official`（GB/T 9704 公文）、`academic`（学术论文）、`thesis`（GB/T 7713 学位论文）、`template`（完全自定义）。除 `template` 外每个预设都有自己的中英文模板对，`template` 复用 academic 模板。
- **Mermaid 渲染**：通过 Mermaid Ink API 将代码块转为 PNG。可在 DOCX 内嵌，也可通过独立 `Mermaid to Image` 工具单独渲染。
- **13 项样式覆盖**：正文/标题字体、字号、行距、四边距均可逐项覆盖。
- **中英文字体分槽**：西文使用 Times New Roman / Arial，中文使用 SimSun / SimHei / FangSong / KaiTi / Microsoft YaHei。
- **Pandoc 离线可用**：`pypandoc-binary` 内置 Pandoc，转换本身无需下载。Mermaid Ink 仍需联网，除非关闭 Mermaid 或配置可访问的自部署端点。

## 样式预设

| 样式 | 正文字体（西文 / 中文） | 字号 | 标题字体（西文 / 中文） | 行距 | 边距 (mm) | 适用标准 |
|------|------------------------|------|--------------------------|------|-----------|---------|
| `technical` | Arial / Microsoft YaHei | 11 pt | Arial / Microsoft YaHei 16/14/12 pt | 1.35 | 19 | 技术博客 / API 文档 |
| `business` | Arial / Microsoft YaHei | 11 pt | Arial / Microsoft YaHei 18/14/12 pt | 1.5 | 25.4 | 商务报告 / 内部备忘录 |
| `official` | Times New Roman / FangSong | 16 pt | Times / SimHei、KaiTi、FangSong 16 pt | 固定 29 磅 | 37/35/28/26 | GB/T 9704 |
| `academic` | Times New Roman / SimSun | 12 pt | Times New Roman / SimHei 16/14/12 pt | 1.5 | 25.4/25.4/31.75/31.75 | 学术论文 / 期刊论文 |
| `thesis` | Times New Roman / SimSun | 12 pt | Times New Roman / SimHei 22/16/14 pt | 1.5 | 30 | GB/T 7713 |
| `template` | 参考文件决定 | — | — | — | — | 完全自定义 |

> `official` 和 `thesis` 的英文模板仅作兼容性配套，无特定英文标准依据。

`official` 和 `thesis` 预设覆盖正文排版、标题和页边距，属于格式近似实现，不生成封面、版记、目录、签章等完整 GB/T 提交文件。

## 如何选择样式

- **国内学位论文 (GB/T 7713)** → `thesis`
- **学术论文 / 期刊论文** → `academic`
- **政府公文 (GB/T 9704)** → `official`
- **商务报告 / PPT 风格** → `business`
- **技术博客 / API 文档** → `technical`
- **IEEE/ACM/Springer 会议模板** → 下载官方模板，用 `template` 样式
- **完全自定义** → `template`

## 参数说明

### Markdown to DOCX（6 项）

| # | 参数 | 类型 | 必填 | 默认值 | 说明 |
|---|------|------|------|--------|------|
| 1 | `markdown_content` | string | 是 | — | Markdown 文本（最大 5MB、最多 5,000 个图片引用；图片请使用 `data:` URI） |
| 2 | `title` | string | 否 | `"Document"` | 输出文件名（不含 `.docx`） |
| 3 | `style_profile` | select | 否 | `academic` | 样式预设 |
| 4 | `reference_language` | select | 否 | `auto` | 模板语言：自动/英文/中文 |
| 5 | `mermaid_enabled` | boolean | 否 | `true` | 是否渲染 Mermaid 代码块 |
| 6 | `mermaid_api_url` | string | 否 | — | 自部署 Mermaid Ink 地址 |

### Markdown to DOCX (Advanced)（19 项）

包含上述 6 项全部参数，加上 13 项样式覆盖：`body_font`、`body_size_pt`、`line_spacing`、`margin_top_mm`、`margin_bottom_mm`、`margin_left_mm`、`margin_right_mm`、`heading1_font`、`heading1_size_pt`、`heading2_font`、`heading2_size_pt`、`heading3_font`、`heading3_size_pt`。全部默认为样式预设值（`0` = 使用默认值）。

字号允许 1–96 pt，行距允许 0.5–4.0，页边距允许 1–50 mm；越界值会回退到当前样式预设。

### Mermaid to Image（2 项）

| # | 参数 | 类型 | 必填 | 默认值 | 说明 |
|---|------|------|------|--------|------|
| 1 | `mermaid_code` | string | 是 | — | Mermaid 图表语法 |
| 2 | `mermaid_api_url` | string | 否 | — | 自部署 Mermaid Ink 地址 |

## 自部署 Mermaid

如果公共服务 `mermaid.ink` 访问慢或不可达，部署自己的实例：

```bash
docker run -d --restart unless-stopped -p 3000:3000 ghcr.io/jihchi/mermaid.ink
```

使用 `docker compose` 部署 Dify 时，在 `docker-compose.yaml` 中添加：

```yaml
mermaid_ink:
  image: ghcr.io/jihchi/mermaid.ink
  restart: unless-stopped
  ports:
    - "3000:3000"
```

然后在工具参数中设置 `mermaid_api_url` 为 `http://<服务器地址>:3000`（compose 内部用 `http://mermaid_ink:3000`）。请直接填写最终地址，插件不会跟随 HTTP 重定向。插件运行所在主机的回环地址（`127.0.0.1`、`::1`）以及各云厂商的元数据端点会被拒绝，因此请填写实例的实际地址，而不是解析到这些地址的域名。

如使用 Dify 的 `.env` 配置：

```ini
MERMAID_INK_URL=http://your-server:3000
```

## 网络与隐私

- **Mermaid Ink**：Mermaid 源码文本会发送至渲染服务。不传输其他文档内容。可通过 `mermaid_enabled=false` 关闭或使用自部署实例。
- **Pandoc**：随 `pypandoc-binary` 内置，并启用 `--sandbox`；Markdown 无法读取本地文件或触发外部图片请求。需要嵌入图片时使用 `data:` URI。完整请求预算为 165 秒，位于插件 180 秒连接时限内；Pandoc stderr 最多保留 1MB。
- **临时文件**：每次转换后自动清理，转换失败时同样会清理。路径只写入插件日志，不会出现在返回给调用方的错误信息里。

完整说明：[PRIVACY.md](../PRIVACY.md)

## 部署调优

### pip 镜像源

自部署 Dify 时，在 `docker/.env` 中设置：

```ini
# 中国大陆 — 阿里云镜像
PIP_MIRROR_URL=https://mirrors.aliyun.com/pypi/simple/

# 其他地区 — 留空，pip 默认走 PyPI 官方源
```

### 沙盒超时

```ini
PLUGIN_PYTHON_ENV_INIT_TIMEOUT=720
PLUGIN_MAX_EXECUTION_TIMEOUT=1800
```

修改后重启：`docker compose down && docker compose up -d`

这些容器级超时不会改变插件内部的 165 秒转换预算。插件必须在 180 秒连接时限内完成，避免 SDK 先于转换流程断开请求。

## 开发

```bash
pip install -r requirements.txt
pip install -r requirements-dev.txt
pytest tests/ -v
python scripts/package.py --output MD2Docx.difypkg
python scripts/verify_package.py MD2Docx.difypkg --source-root .
# 仅限 Linux：Dify CLI 的本地运行环境会创建 .venv/bin/python
python scripts/smoke_package.py MD2Docx.difypkg
```

设置 `RUN_LIVE_MERMAID=1` 后运行 `pytest tests/test_mermaid_live.py -v`，可验证公共 Mermaid Ink 服务；普通测试不依赖外部网络。

仓库：[mdocx-converter](https://github.com/AlexMultiAgent/mdocx-converter)

## 许可证

本项目采用 [Apache License, Version 2.0](../LICENSE) 许可协议。署名信息见
[NOTICE](../NOTICE)，第三方组件（包括由 `pypandoc-binary` 提供、以独立程序方式调用的
Pandoc，GPL-2.0-or-later）见 [THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md)。

0.5.2 及更早版本以 MIT 许可证发布，其原有许可条款继续适用于这些版本。
