# AndroidJna-dispatch

为 AnmicanLauncher 提供 **Android arm64-v8a / API 29+** 的 JNA 原生分发库（`libjnidispatch.so`）。
本仓库不重新编译 JNA，而是根据 [build-manifest.json](build-manifest.json) 从 Maven Central 拉取锁定版本的官方 AAR、校验哈希与 ELF64 结构，并按启动器统一的交换清单格式打包发布。

## 配置说明（`build-manifest.json`）

- `version`：上游 `net.java.dev.jna:jna` 版本号（如 `"5.19.1"`）。
- `compatibleVersions`：该二进制可匹配的 Minecraft `version.json` 中声明的 JNA 版本号列表（`5.17.0` 与 `5.19.1` 的 ARM64 SO 字节完全一致，同时覆盖 `5.19.1-mojang`）。
- `aarSha256`：`jna-{version}.aar` 的 SHA-256 校验值。
- `replaces`（可选）：仅在需要淘汰旧版高危二进制时添加，`{"sha256": [...], "reason": "..."}`，用于启动器导入时提示用户移除旧版本。

## 本地运行

仅需 Python **3.12+**（仅使用标准库）：

```sh
python build.py
```

只下载并校验缓存 AAR，或完全离线打包：

```sh
python build.py --fetch-only
python build.py --offline
```

产出位于 `dist/`：

- `jna-{version}-android-arm64.zip`：包含 `manifest.json`、`arm64-v8a/libjnidispatch.so` 与 `licenses/jna/`（`LICENSE`、`AL2.0`、`LGPL2.1`）。
- `manifest.json`：标准交换清单副本（`schemaVersion` 为 `1`，不含 `group`）。
- `SHA256SUMS`：产物 ZIP 的 SHA-256 校验文件。

## 发布

推送 `main` 分支或 PR 会自动拉取并校验打包上传 artifact；推送带版本号的标签（例如 `5.19.1-android.1`）后自动创建 GitHub Release。

## 许可说明

本仓库自身的分发脚本与配置采用 [MIT 协议](LICENSE)开源；打包产出的 JNA 原生库保留上游双重许可证（`Apache-2.0` / `LGPL-2.1`），许可证文本已随包附带在产物 `licenses/jna/` 目录中。
