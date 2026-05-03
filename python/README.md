# Python 版 kimi-free-api

这是当前仓库 `kimi-free-api` 中新增的 **Python 子目录 MVP 实现**，使用 **FastAPI + httpx + uvicorn** 对现有 TypeScript 版的最小核心能力做并行重构。**当前仓库主实现仍然是 TypeScript/Koa**，`python/` 目录适合作为独立运行的 MVP/参考实现。

当前目录结构：

```text
python/
├─ app/
├─ tests/
├─ requirements.txt
├─ run.py
├─ .env.example
└─ .conversation_state.json   # 运行后按需生成
```

## 已实现能力

- `POST /v1/chat/completions`
- 支持非流式输出
- 支持流式 SSE 输出
- 支持 `conversation_id` 连续对话
- 支持自动续用上次会话 id
- 支持 `reset_conversation=true` 强制新建会话
- 支持 `use_search`
- `GET /v1/models`（仅用于 OpenAI 兼容展示，不代表已实现真实上游模型切换）
- `POST /token/check`
- Kimi Connect framed 请求/响应适配
- 流式错误事件输出

## 依赖安装

先进入 `python/` 目录：

```bash
cd python
```

安装依赖：

```bash
pip install -r requirements.txt
```

## 环境变量

Python 版当前复用了与 TypeScript 版接近的环境变量语义。你也可以直接复制当前目录下的 `.env.example` 作为参考配置模板。**程序启动时会自动读取 `python/.env`；如果同时设置了系统环境变量，则系统环境变量优先级更高。**

### 必需或常用变量

- `REFRESH_TOKEN`
  - 历史沿用的变量名
  - 兼容历史拼写：`REFRESF_TOKEN`
  - **这里实际填写的必须是 Kimi 网页 access token，不是 refresh token**
- `SERVER_HOST`
  - 监听地址，默认 `0.0.0.0`
- `SERVER_PORT`
  - 监听端口，默认 `8000`

### 自动续聊相关变量

- `AUTO_CONVERSATION_ENABLED`
  - 是否启用自动续聊，默认 `true`
- `INITIAL_CONVERSATION_ID`
  - 当本地没有历史会话时使用的初始 conversation id，可留空

### 可选变量

- `KIMI_COOKIE`
- `KIMI_DEVICE_ID`
- `KIMI_SESSION_ID`
- `KIMI_REFERER`

如果未提供 `KIMI_DEVICE_ID` / `KIMI_SESSION_ID`，程序会自动生成。

## 关于 token 来源

当前 Python 版已经调整为：

- **请求 Kimi 上游时，只使用环境变量或 `python/.env` 中配置的默认 token**
- **不会再使用 `/v1/chat/completions` 请求头里的 `Authorization` 作为上游 token**

也就是说：

- `/v1/chat/completions` 传入的 `Authorization` 当前不会透传到 Kimi 上游
- 你必须在环境变量或 `python/.env` 中配置：
  - `REFRESH_TOKEN`
  - 或兼容旧拼写 `REFRESF_TOKEN`

## 自动续聊机制

当前 Python 版已支持本地自动续聊，会在 `python/.conversation_state.json` 中保存最近一次成功对话返回的 `id`。

### 续聊优先级

每次请求实际使用的 `conversation_id` 顺序如下：

1. 如果请求体里传了 `reset_conversation=true`
   - 本次强制新建对话
2. 否则如果请求里显式传了 `conversation_id`
   - 优先使用它
3. 否则如果本地状态文件里有 `last_conversation_id`
   - 默认续用上次会话
4. 否则如果配置了 `INITIAL_CONVERSATION_ID`
   - 使用它作为初始种子值
5. 否则
   - 不带 `conversation_id`，由上游新建对话

### 关键说明

- `KIMI_SESSION_ID` 不是聊天续聊 id，不能替代 `conversation_id`
- 运行态会话状态存在 `python/.conversation_state.json`
- `python/.env` 只存静态配置，不存“上次会话 id”

## 启动方式

在 `python/` 目录下直接运行：

```bash
python run.py
```

默认监听地址：

```text
0.0.0.0:8000
```

本地访问时建议使用：

```text
http://127.0.0.1:8000
```

启动后可访问：

- 根路径：`GET /`
- 模型列表：`GET /v1/models`
- 聊天接口：`POST /v1/chat/completions`
- Token 检测：`POST /token/check`

## 关于模型字段

当前 Python 实现最稳妥的请求方式是使用：

```json
{
  "model": "kimi"
}
```

原因是当前真正参与上游请求构造的模型逻辑非常有限：

- 默认按 `kimi` 处理
- 只有当 `model` 是 **20 位小写字母数字串** 时，才会映射为上游 `kimiplusId`
- `/v1/models` 返回的 `moonshot-v1`、`moonshot-v1-8k`、`moonshot-v1-32k`、`moonshot-v1-128k`、`moonshot-v1-vision` 当前主要是为了 **兼容展示** 和保持与现有 TypeScript 版接口风格接近

这意味着：

- `/v1/models` 当前返回的是 **兼容性模型列表**
- 这些模型名**不代表 Python 版已经实现真实的上游模型切换能力**
- 如果你只是使用或验证当前 Python MVP，建议继续使用 `model: "kimi"`

## 接口示例

### 1) 检查 token

```bash
curl -X POST "http://127.0.0.1:8000/token/check" \
  -H "Content-Type: application/json" \
  -d "{\"token\":\"your_kimi_token\"}"
```

### 2) 非流式聊天

> 当前 `/v1/chat/completions` 的 `Authorization` 不会透传到 Kimi 上游，真正生效的是环境变量或 `python/.env` 中配置的默认 token。

```bash
curl -X POST "http://127.0.0.1:8000/v1/chat/completions" \
  -H "Content-Type: application/json" \
  -d "{\
    \"model\": \"kimi\",\
    \"stream\": false,\
    \"use_search\": true,\
    \"messages\": [\
      {\"role\":\"user\",\"content\":\"你好，请介绍一下你自己\"}\
    ]\
  }"
```

### 3) 流式聊天

```bash
curl -N -X POST "http://127.0.0.1:8000/v1/chat/completions" \
  -H "Content-Type: application/json" \
  -d "{\
    \"model\": \"kimi\",\
    \"stream\": true,\
    \"use_search\": true,\
    \"messages\": [\
      {\"role\":\"user\",\"content\":\"给我一句简短问候\"}\
    ]\
  }"
```

### 4) 显式切换到指定会话

```bash
curl -X POST "http://127.0.0.1:8000/v1/chat/completions" \
  -H "Content-Type: application/json" \
  -d "{\
    \"model\": \"kimi\",\
    \"conversation_id\": \"your_target_chat_id\",\
    \"messages\": [\
      {\"role\":\"user\",\"content\":\"继续这个会话\"}\
    ]\
  }"
```

### 5) 清空并新建对话

```bash
curl -X POST "http://127.0.0.1:8000/v1/chat/completions" \
  -H "Content-Type: application/json" \
  -d "{\
    \"model\": \"kimi\",\
    \"reset_conversation\": true,\
    \"messages\": [\
      {\"role\":\"user\",\"content\":\"从新话题开始\"}\
    ]\
  }"
```

## 当前限制

这是一个 MVP，当前有这些限制：

- 默认自动续聊依赖本地状态文件，适合单实例运行
- 只取最后一条 `role=user` 的文本内容；若 `content` 为数组，仅提取其中的 `type=text`，忽略 `image_url` / `file`
- 暂不支持真正的图片/文件上游能力
- 暂不支持复杂 tools/function calling
- `usage` 当前是 **固定占位值**（目前固定返回 `prompt_tokens=1`、`completion_tokens=1`、`total_tokens=2`），**不反映真实 token 消耗**

## 测试

运行全部 Python 测试：

```bash
python -m pytest tests
```

如果在仓库根目录执行，也可以用：

```bash
python -m pytest "D:/code/program/chatapi/kimi-free-api/python/tests"
```
