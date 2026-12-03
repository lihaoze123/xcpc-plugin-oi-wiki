# xcpc-plugin-oi-wiki

XCPC Workstation 官方离线算法百科插件：**OI Wiki**（纯声明式 `knowledge_pack`，零 JavaScript、免信任弹窗）。

## 安装方式

在 XCPC Workstation 桌面端打开 **扩展（Extensions）**，搜索并安装 **OI Wiki**，启用后自动建立离线全文与导航索引，在 **资讯 → 百科** 中即可离线阅读并与算法技能树联动。

## 内容来源与许可

- **上游仓库**：[OI-wiki/OI-wiki](https://github.com/OI-wiki/OI-wiki)
- **内容许可**：[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) 附加 [The Star And Thank Author License (SATA)](https://github.com/zTrix/sata-license)
- **打包脚本许可**：MIT License

本插件仅对上游 Markdown 文档与静态资源做离线打包（剔除 `.ai` / `.tex` / `.excalidraw` 等非阅读源文件），不修改原文内容，并在每篇词条页脚保留完整 TASL 署名与 SATA 致谢提示。

## 本地构建与校验

```bash
python3 scripts/build.py --xcpc-bin /path/to/xcpc
```

常用参数：

- `--upstream <dir>`：复用本地已克隆的 `OI-wiki` 仓库，避免重复下载
- `--version <semver>`：指定插件版本号（默认使用当天日期 `YYYY.M.D`）
- `--out <dir>`：输出目录（默认 `dist/`）
