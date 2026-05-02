# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目概述

这是一个基于 Koa 的 Kimi Web 逆向代理服务，对外暴露 OpenAI 兼容接口，核心入口是 `/v1/chat/completions`。当前实现已迁移到 `www.kimi.com` 的新聊天协议，通过 `ChatService/Chat` 的 Connect framed request/response 与上游通信，并将结果转换为 OpenAI 风格的同步与流式输出。

## 常用命令

```bash
# 安装依赖
npm install

# 开发模式：监听 src/index.ts，构建到 dist 后自动启动
npm run dev

# 生产构建
npm run build

# 启动构建产物
npm start

# 本地交互式测试
npm run test:interactive

# 本地交互式流式测试
npm run test:interactive:stream
```

## 运行与配置

- 默认开发配置来自 `configs/dev/service.yml` 和 `configs/dev/system.yml`。
- 也可通过环境变量或命令行参数覆盖：`SERVER_ENV`、`SERVER_NAME`、`SERVER_HOST`、`SERVER_PORT`，以及 `--env --name --host --port`；解析逻辑在 `src/lib/environment.ts`。
- `npm run dev`/`npm start` 启动的是 `dist/index.js`，不是直接运行 TypeScript 源码。
- 当前默认 token 从 `.env`/环境变量读取，语义是 **Kimi 网页 access token**，不是旧版 refresh token。
- 可选通过环境变量配置浏览器上下文：
  - `KIMI_COOKIE`
  - `KIMI_DEVICE_ID`
  - `KIMI_SESSION_ID`
  - `KIMI_REFERER`

## 高层架构

### 启动链路

- `src/index.ts`：进程入口，加载环境、配置、全局异常处理、路由并启动 HTTP 服务。
- `src/lib/initialize.ts`：注册 `uncaughtException`、`unhandledRejection`、`SIGTERM`、`SIGINT` 等全局处理。
- `src/lib/server.ts`：封装 Koa app、CORS、range、body parser、统一异常处理和路由挂载。
- `src/daemon.ts`：独立守护进程入口，崩溃后重启子进程并写入 `logs/daemon.log`。

### 配置层

- `src/lib/config.ts` 聚合两类配置：
  - `service-config.ts`：服务名、监听地址、端口、URL 前缀、对外绑定地址。
  - `system-config.ts`：日志、临时目录、public 目录、请求体大小限制、调试开关。
- 配置文件按环境从 `configs/<env>/service.yml` 和 `configs/<env>/system.yml` 加载；默认环境是 `dev`。
- `src/lib/environment.ts` 负责读取 `.env` 与进程环境变量，提供默认 access token 和可选浏览器上下文配置。

### 路由与请求处理

- `src/api/routes/index.ts` 注册全部路由。
- `src/api/routes/chat.ts` 是核心 OpenAI 兼容入口：
  - `POST /v1/chat/completions`
  - 优先使用请求头 `Authorization`，否则回退到环境变量中的默认 access token
  - 支持读取 `conversation_id`，并映射到上游 `chatId` 实现续聊
  - 根据 `stream` 切到同步或 SSE 流式响应
- 其他辅助接口：
  - `GET /v1/models`：返回固定模型列表
  - `POST /token/check`：通过 `www.kimi.com/api/user` 检测当前 access token 是否可用
  - `GET /`：返回欢迎页

### Kimi 新协议适配核心

核心逻辑集中在 `src/api/controllers/chat.ts`：

1. **鉴权与用户上下文**
   - 直接使用网页 access token 访问 `https://www.kimi.com/api/user?t=...`。
   - 用返回的用户 id 作为 `x-traffic-id`，并在进程内短期缓存。

2. **请求编码**
   - 上游聊天接口是：`POST https://www.kimi.com/apiv2/kimi.gateway.chat.v1.ChatService/Chat`
   - 请求体不是普通 JSON，而是 **Connect framed body**：1 字节 flag + 4 字节长度 + UTF-8 JSON payload。
   - 当前 MVP 仅支持纯文本消息，支持 `use_search` 映射为默认 search tool。
   - 若传入 `conversation_id`，会作为 `chatId` 透传到上游，实现同一会话的连续对话。

3. **响应解码**
   - 上游返回也是 Connect framed 流。
   - 通过 `extractConnectFrames()` 解包，再消费 patch 事件：
     - `op=set, mask=block.text`
     - `op=append, mask=block.text.content`
   - 非流式聚合成 OpenAI `chat.completion`，流式转换成 `chat.completion.chunk`。

4. **当前能力边界**
   - 已支持：
     - OpenAI 兼容 `/v1/chat/completions`
     - 同步输出
     - 流式 SSE 输出
     - 本地交互式测试脚本
     - 基于 `conversation_id` 的连续对话
   - 暂未迁移：
     - 文件上传
     - 图片解析
     - 旧协议相关辅助接口

## 代码阅读优先级

如果要快速理解或修改核心行为，优先看这些文件：

1. `src/api/controllers/chat.ts`
2. `src/api/routes/chat.ts`
3. `src/lib/environment.ts`
4. `src/lib/server.ts`
5. `src/lib/config.ts`

## 当前测试建议

- 优先用 `npm run test:interactive` 或 `npm run test:interactive:stream` 验证本地服务。
- 交互脚本当前支持：
  - 自动保存并复用 `conversationId`
  - `show` 查看当前状态（baseUrl / model / stream / useSearch / conversationId / sessionFile）
  - `reset` 清空当前会话
  - `new` 开始新会话（`reset` 的语义化别名）
  - `save` 将当前 `conversationId` 持久化到 `.interactive-session.json`
  - `load` 从 `.interactive-session.json` 恢复会话
  - `exit` / `quit` 退出
- 如果手工用 Windows `curl` 发送中文，可能会遇到终端编码问题；优先用英文、Node/Python 客户端或交互脚本验证。
- 若 Kimi 再次调整浏览器上下文校验，优先检查 `KIMI_COOKIE`、`KIMI_DEVICE_ID`、`KIMI_SESSION_ID` 等环境变量配置。

