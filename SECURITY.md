# Security Policy

## Supported versions

公开维护从 `v3.0.2` 开始。通常只为最新公开版本提供安全修复；如问题影响仍可下载的历史版本，公告会明确列出受影响范围与升级建议。

| Version | Supported |
|---|---|
| 3.0.2 | Yes |
| Earlier local-only versions | Not published |

## Report a vulnerability privately

请使用仓库 Security 页面中的 **Report a vulnerability** 私密提交：

<https://github.com/xiaoxue-xu/travel-plan-publisher/security/advisories/new>

如果该入口暂时不可用，请通过维护者的 [GitHub 主页](https://github.com/xiaoxue-xu) 联系并请求建立私密沟通渠道。不要先创建公开 Issue、Discussion 或 Pull Request。

报告建议包含：

- 受影响版本、文件或功能；
- 可复现的最小步骤和实际影响；
- 已采取的临时缓解措施；
- 不含真实凭证、Cookie 或个人数据的概念验证；
- 你希望使用的署名方式，或是否保持匿名。

维护者会尽快确认收到报告，并在完成复现和风险判断后沟通修复与披露安排。请在双方商定披露时间前保持信息私密。

## Credential safety

**禁止在公开 Issue、Discussion、Pull Request、日志或示例工作包中粘贴任何真实凭证。** 这包括但不限于：

- FlyAI API Key 或 Authorization；
- 小红书 Cookie、`xsec_token`、导出的认证文件或浏览器 profile 数据；
- GitHub、Notion、飞书/Lark 的访问令牌；
- 私钥、密码、个人身份数据和未脱敏的供应商响应。

若凭证已被公开，应立即在对应服务中撤销或轮换，再私密报告泄露位置。删除 GitHub 页面上的文本不能保证凭证已从 Git 历史、缓存或通知中消失。

## Scope

欢迎报告本仓库原创脚本和工作流中的凭证泄露、路径穿越、任意文件写入、服务端请求伪造、危险命令执行、发布验证绕过及供应链风险。第三方平台本身的问题请同时遵循其安全报告渠道；不要对不属于你的账号、内容或系统进行测试。
