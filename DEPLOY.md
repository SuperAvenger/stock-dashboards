# 🚀 部署指南

> **安全红线**：本仓库因托管 GitHub Pages（免费计划）而为公开（Public）仓库。**严禁**在文档、代码、配置或提交记录中写入任何真实 `LONGPORT_APP_KEY`、`LONGPORT_APP_SECRET`、`LONGPORT_ACCESS_TOKEN`、`FEISHU_WEBHOOK` 或 `ARCHIVE_REPO_TOKEN`。所有凭据必须仅通过 GitHub Actions Secrets 注入。

## 第一步：配置 GitHub Secrets

进入仓库 → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**：

| Name | 示例占位（请替换为真实值） | 说明 |
|------|----------------------------|------|
| `LONGPORT_APP_KEY` | `<your_longport_app_key>` | 长桥 OpenAPI App Key |
| `LONGPORT_APP_SECRET` | `<your_longport_app_secret>` | 长桥 OpenAPI App Secret |
| `LONGPORT_ACCESS_TOKEN` | `<your_longport_access_token>` | 长桥 OpenAPI Access Token（90 天有效期） |
| `FEISHU_WEBHOOK` | `https://open.feishu.cn/open-apis/bot/v2/hook/<your_webhook_token>` | 飞书自定义群机器人 Webhook |
| `ARCHIVE_REPO_TOKEN` | `<optional_fine_grained_pat>` | 可选：仅授权 `SuperAvenger/ops-data-archive` Contents Read/Write 的细粒度 PAT，用于集中月度归档 |

> 注意：AI 资讯日报已独立由 `SuperAvenger/ai-news-daily` 仓库负责，本仓库**不需要**配置 `DEEPSEEK_API_KEY`。

## 第二步：启用 GitHub Actions 与 Pages

1. 进入仓库 → **Settings** → **Pages** → Source 选择 **GitHub Actions**。
2. 进入 **Actions** 标签页，确认 **Daily Stock Dashboards** 工作流为启用状态。
3. 需要手工触发全量快照时，可在 **Run workflow** 中勾选 `push_full_snapshot`。

## 在线看板地址

- 🇭🇰 港股：`https://SuperAvenger.github.io/stock-dashboards/hk-dashboard.html`
- 🇺🇸 美股：`https://SuperAvenger.github.io/stock-dashboards/us-dashboard.html`

---

## ⚠️ Token 过期与轮换提醒

长桥 `LONGPORT_ACCESS_TOKEN` 有效期约 90 天。到期前提前 7 天需：

1. 在长桥开发者后台重新生成 Access Token。
2. 更新 GitHub Secrets 中的 `LONGPORT_ACCESS_TOKEN`（及必要的 App Key/Secret）。
3. 观察下一次工作日定时运行结果，确认看板与飞书推送正常。
