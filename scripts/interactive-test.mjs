#!/usr/bin/env node
import { createInterface } from 'node:readline/promises';
import { stdin as input, stdout as output } from 'node:process';
import fs from 'node:fs/promises';
import path from 'node:path';

const SESSION_FILE = path.resolve('.interactive-session.json');

function parseArgs(argv) {
  const result = {};
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (!arg.startsWith('--')) continue;
    const key = arg.slice(2);
    const next = argv[i + 1];
    if (!next || next.startsWith('--')) {
      result[key] = 'true';
      continue;
    }
    result[key] = next;
    i += 1;
  }
  return result;
}

function parseBoolean(value, defaultValue) {
  if (value == null) return defaultValue;
  return ['1', 'true', 'yes', 'on'].includes(String(value).toLowerCase());
}

async function saveConversation(conversationId) {
  const payload = { conversationId: conversationId || null };
  await fs.writeFile(SESSION_FILE, JSON.stringify(payload, null, 2), 'utf8');
}

async function loadConversation() {
  try {
    const content = await fs.readFile(SESSION_FILE, 'utf8');
    const payload = JSON.parse(content);
    return payload?.conversationId || null;
  } catch {
    return null;
  }
}

async function chatOnce({ baseUrl, model, useSearch, stream, prompt, conversationId }) {
  const requestBody = {
    model,
    messages: [{ role: 'user', content: prompt }],
    stream,
    use_search: useSearch,
    ...(conversationId ? { conversation_id: conversationId } : {}),
  };

  const response = await fetch(`${baseUrl}/v1/chat/completions`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(requestBody),
  });

  if (!response.ok) {
    const text = await response.text();
    throw new Error(`HTTP ${response.status}: ${text}`);
  }

  if (!stream) {
    const data = await response.json();
    const content = data?.choices?.[0]?.message?.content ?? '';
    return {
      content,
      raw: data,
      conversationId: data?.id || conversationId || null,
    };
  }

  if (!response.body) {
    throw new Error('响应体为空，无法读取流式输出');
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  let fullText = '';
  let nextConversationId = conversationId || null;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split(/\r?\n\r?\n/);
    buffer = parts.pop() || '';

    for (const part of parts) {
      const lines = part.split(/\r?\n/).filter(Boolean);
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        const payload = line.slice(6);
        if (payload === '[DONE]') {
          output.write('\n');
          return { content: fullText, conversationId: nextConversationId };
        }
        const data = JSON.parse(payload);
        nextConversationId = data?.id || nextConversationId;
        const delta = data?.choices?.[0]?.delta?.content || '';
        if (delta) {
          fullText += delta;
          output.write(delta);
        }
      }
    }
  }

  output.write('\n');
  return { content: fullText, conversationId: nextConversationId };
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const baseUrl = args['base-url'] || process.env.TEST_BASE_URL || 'http://127.0.0.1:8000';
  const model = args.model || process.env.TEST_MODEL || 'kimi';
  const stream = parseBoolean(args.stream ?? process.env.TEST_STREAM, false);
  const useSearch = parseBoolean(args['use-search'] ?? process.env.TEST_USE_SEARCH, true);
  let conversationId = null;

  output.write(`交互测试已启动\n`);
  output.write(`baseUrl=${baseUrl}\nmodel=${model}\nstream=${stream}\nuseSearch=${useSearch}\nconversationId=${conversationId}\n`);
  output.write(`输入 exit 或 quit 退出，输入 show 查看状态，输入 reset 或 new 开始新会话，输入 save 保存会话，输入 load 读取会话。\n\n`);

  const rl = createInterface({ input, output });

  try {
    while (true) {
      const prompt = (await rl.question('你: ')).trim();
      if (!prompt) continue;
      const command = prompt.toLowerCase();
      if (['exit', 'quit'].includes(command)) break;
      if (command === 'show') {
        output.write(`当前状态\nbaseUrl=${baseUrl}\nmodel=${model}\nstream=${stream}\nuseSearch=${useSearch}\nconversationId=${conversationId || '[空]'}\n\nsessionFile=${SESSION_FILE}\n\n`);
        continue;
      }
      if (command === 'reset' || command === 'new') {
        conversationId = null;
        output.write('已开始新会话（conversationId 已清空）\n\n');
        continue;
      }
      if (command === 'save') {
        await saveConversation(conversationId);
        output.write(`已保存 conversationId 到 ${SESSION_FILE}\n\n`);
        continue;
      }
      if (command === 'load') {
        conversationId = await loadConversation();
        output.write(`已加载 conversationId: ${conversationId || '[空]'}\n\n`);
        continue;
      }

      try {
        output.write('Kimi: ');
        const result = await chatOnce({ baseUrl, model, useSearch, stream, prompt, conversationId });
        conversationId = result.conversationId || conversationId;
        if (!stream) {
          output.write(`${result.content || '[空回复]'}\n`);
        }
        output.write(`当前 conversationId: ${conversationId || '[空]'}\n\n`);
      } catch (error) {
        output.write(`\n[请求失败] ${error.message}\n\n`);
      }
    }
  } finally {
    rl.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});

