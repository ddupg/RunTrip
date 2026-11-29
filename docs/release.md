# 发版指南

本文面向 RunTrip 项目维护者。Android 后续版本必须使用同一签名，release keystore 和密码需要安全、分开备份，不能依赖 GitHub Secrets 作为备份。

## 日常发布

在 [GitHub Actions](https://github.com/ddupg/RunTrip/actions) 打开 **Publish RunTrip**，选择 `main` 和版本类型，点击 **Run workflow**。例如从 `1.0.2` 出发，`patch`（默认）升到 `1.0.3`，`minor` 升到 `1.1.0`，`major` 升到 `2.0.0`。三种发布的 `versionCode` 都递增 1。

工作流创建只更新版本号的 PR，等 PR CI 通过后合并，再等合并提交的主线 CI 通过并在该提交打 tag。现有 **Release APK** 流水线随后构建签名 APK。发布前会与上一稳定版比对签名证书，上传后会重新下载 APK 和校验文件，核对包名、版本以及 SHA-256。全部通过后，**Publish RunTrip** 的运行摘要会给出下载链接。

若某一步失败，先打开运行摘要里的对应 CI 检查原因。该 CI 重跑成功后，在原 **Publish RunTrip** 运行上选择 **Re-run failed jobs**，让它沿用原版本和已完成的步骤。

## 自动化验证

向 `main` 推送、提交 Pull Request 或推送发版 tag 时，CI 运行单元测试、Android Lint、Debug / Release 构建，并检查 `app/schemas/` 中已跟踪的修改和未跟踪的新文件；schema 变化必须提交。

独立任务在 Android 16（API 36）模拟器运行 `connectedDebugAndroidTest`，覆盖地区选择、训练和「我」页面。失败测试报告、Debug APK 和 Room schema 保留 14 天。本地构建与设备测试命令见[开发指南](development.md#环境与构建)。

发版复用以上验证，全部通过后才构建签名 APK 并发布 GitHub Release；验证任务不接收签名 secrets。

## 版本管理

版本号由 `gradle.properties` 中的两个属性管理：

- `runTripVersionName`
- `runTripVersionCode`

每次发版：

1. 通过独立 Pull Request 更新两个版本属性。
2. 合并 Pull Request，并确认 CI 通过。
3. 在合并后的 commit 上创建与 `runTripVersionName` 一致的 `vX.Y.Z` tag。
4. 推送 tag，等待 GitHub Release 流水线完成。
5. 下载 APK，并用随附的 SHA-256 文件校验完整性。

发版流水线会校验 tag 与代码中的版本号一致，避免从错误的 commit 发布。

## 首次配置发版令牌

在 GitHub 创建[细粒度个人访问令牌](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens#creating-a-fine-grained-personal-access-token)。选择仓库所有者 `ddupg`，在 **Only select repositories** 中只选 `RunTrip`。仓库权限设为 `Contents` 和 `Pull requests` 读写，`Actions` 只读。

在仓库 **Settings → Environments → release-automation** 下添加环境 Secret `RUNTRIP_RELEASE_TOKEN`，填入令牌。部署规则只允许分支 `main`。令牌到期后，用相同权限生成新令牌并更新该 Secret。

## 首次配置签名

在 GitHub 仓库的 `Settings → Secrets and variables → Actions` 中配置：

- `RUNTRIP_KEYSTORE_BASE64`：release keystore 文件的 Base64 内容
- `RUNTRIP_KEYSTORE_PASSWORD`：keystore 密码
- `RUNTRIP_KEY_ALIAS`：签名 key alias
- `RUNTRIP_KEY_PASSWORD`：签名 key 密码

生成 keystore：

```bash
keytool -genkeypair -v \
  -keystore runtrip-release.jks \
  -alias runtrip \
  -keyalg RSA \
  -keysize 4096 \
  -validity 10000
```

在 macOS 上复制 Base64 内容：

```bash
base64 -i runtrip-release.jks | pbcopy
```

不要提交 keystore 或密码。将 keystore 加密备份，并把密码保存在独立的密码管理器中。

## 手动发版

在版本 Pull Request 已合并、合并提交的 CI 已通过且本地分支指向该提交后执行：

```bash
git tag -a vX.Y.Z -m "RunTrip vX.Y.Z"
git push origin vX.Y.Z
```

以 `v` 开头的 tag 会触发 `.github/workflows/release.yml`。流水线会：

1. 运行上述自动化验证。
2. 校验 tag 与 `runTripVersionName` 一致，构建签名 APK，并与上一稳定版的签名证书比对。
3. 创建 GitHub Release 并上传：
   - `RunTrip-vX.Y.Z.apk`
   - `RunTrip-vX.Y.Z.apk.sha256`
4. 重新下载并校验 APK 的包名、版本和 SHA-256。
