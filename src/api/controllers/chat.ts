import { PassThrough } from "stream";
import _ from 'lodash';
import axios from 'axios';

import APIException from "@/lib/exceptions/APIException.ts";
import EX from "@/api/consts/exceptions.ts";
import logger from '@/lib/logger.ts';
import util from '@/lib/util.ts';
import environment from '@/lib/environment.ts';

const MODEL_NAME = 'kimi';
const MAX_RETRY_COUNT = 3;
const RETRY_DELAY = 5000;
const KIMI_ORIGIN = 'https://www.kimi.com';
const CHAT_ENDPOINT = `${KIMI_ORIGIN}/apiv2/kimi.gateway.chat.v1.ChatService/Chat`;
const USER_ENDPOINT = `${KIMI_ORIGIN}/api/user`;
const DEFAULT_SCENARIO = 'SCENARIO_K2D5';
const DEFAULT_VERSION = '1.0.0';
const DEFAULT_LANGUAGE = 'zh-CN';
const DEVICE_ID = environment.kimiDeviceId || util.generateRandomString({ length: 19, charset: 'numeric' });
const SESSION_ID = environment.kimiSessionId || util.generateRandomString({ length: 19, charset: 'numeric' });
const PROFILE_CACHE = new Map<string, { id: string; refreshAt: number }>();

type ChatPatchEvent = {
  op?: string;
  mask?: string;
  eventOffset?: number;
  chat?: { id?: string; name?: string };
  block?: {
    id?: string;
    parentId?: string;
    text?: { content?: string };
  };
};

function normalizeAuthorization(token: string) {
  return `Bearer ${token}`;
}

function buildCookie(token: string) {
  const customCookie = environment.kimiCookie?.trim();
  if (customCookie) {
    return customCookie.includes('kimi-auth=') ? customCookie : `${customCookie}; kimi-auth=${token}`;
  }
  return `kimi-auth=${token}`;
}

function buildBaseHeaders(token: string, trafficId?: string, extraHeaders: Record<string, string> = {}) {
  const authorization = normalizeAuthorization(token);
  return {
    'Accept': '*/*',
    'Accept-Encoding': 'gzip, deflate, br, zstd',
    'Accept-Language': `${DEFAULT_LANGUAGE},zh;q=0.9`,
    'Authorization': authorization,
    'Connect-Protocol-Version': '1',
    'Content-Type': 'application/connect+json',
    'Cookie': buildCookie(token),
    'Origin': KIMI_ORIGIN,
    'Priority': 'u=1, i',
    'R-Timezone': 'Asia/Shanghai',
    'Referer': environment.kimiReferer || `${KIMI_ORIGIN}/`,
    'Sec-Ch-Ua': '"Not;A=Brand";v="99", "Google Chrome";v="139", "Chromium";v="139"',
    'Sec-Ch-Ua-Mobile': '?0',
    'Sec-Ch-Ua-Platform': '"Windows"',
    'Sec-Fetch-Dest': 'empty',
    'Sec-Fetch-Mode': 'cors',
    'Sec-Fetch-Site': 'same-origin',
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36',
    'X-Language': DEFAULT_LANGUAGE,
    'X-Msh-Device-Id': DEVICE_ID,
    'X-Msh-Platform': 'web',
    'X-Msh-Session-Id': SESSION_ID,
    'X-Msh-Version': DEFAULT_VERSION,
    ...(trafficId ? { 'X-Traffic-Id': trafficId } : {}),
    ...extraHeaders,
  };
}

async function getUserProfile(token: string) {
  const cached = PROFILE_CACHE.get(token);
  if (cached && cached.refreshAt > Date.now()) {
    return cached;
  }
  const result = await axios.get(`${USER_ENDPOINT}?t=${Date.now()}`, {
    headers: buildBaseHeaders(token),
    timeout: 15000,
    validateStatus: () => true,
  });
  if (result.status === 401) {
    throw new APIException(EX.API_TOKEN_EXPIRES);
  }
  if (result.status >= 400 || !_.isString(result.data?.id)) {
    throw new APIException(EX.API_REQUEST_FAILED, `[请求kimi失败]: ${result.status}`);
  }
  const profile = {
    id: result.data.id,
    refreshAt: Date.now() + 5 * 60 * 1000,
  };
  PROFILE_CACHE.set(token, profile);
  return profile;
}

function ensureTextOnly(messages: any[]) {
  const hasUnsupported = messages.some(message => Array.isArray(message.content));
  if (hasUnsupported) {
    throw new APIException(EX.API_REQUEST_PARAMS_INVALID, '当前版本暂不支持 file/image_url 输入');
  }
}

function getLatestUserText(messages: any[]) {
  const latestUserMessage = [...messages].reverse().find(message => message?.role === 'user');
  if (!latestUserMessage || !_.isString(latestUserMessage.content) || !latestUserMessage.content.trim()) {
    throw new APIException(EX.API_REQUEST_PARAMS_INVALID, '缺少有效的用户文本消息');
  }
  return latestUserMessage.content.trim();
}

function buildTools(useSearch: boolean) {
  if (!useSearch) return [];
  return [{
    type: 'TOOL_TYPE_SEARCH',
    search: {},
  }];
}

function buildChatRequest(model = MODEL_NAME, messages: any[], useSearch = true, refConvId?: string) {
  ensureTextOnly(messages);
  const content = getLatestUserText(messages);
  const chatRequest: any = {
    scenario: DEFAULT_SCENARIO,
    tools: buildTools(useSearch),
    message: {
      role: 'user',
      blocks: [
        {
          message_id: '',
          text: {
            content,
          },
        },
      ],
      scenario: DEFAULT_SCENARIO,
    },
    options: {
      thinking: false,
    },
  };
  if (refConvId) {
    chatRequest.chatId = refConvId;
  }
  if (/^[0-9a-z]{20}$/.test(model)) {
    chatRequest.kimiplusId = model;
  }
  return chatRequest;
}

function encodeConnectBody(payload: any) {
  const json = JSON.stringify(payload);
  const body = Buffer.from(json, 'utf8');
  const frame = Buffer.alloc(5);
  frame.writeUInt8(0, 0);
  frame.writeUInt32BE(body.length, 1);
  return Buffer.concat([frame, body]);
}

async function requestChatStream(chatRequest: any, token: string) {
  const profile = await getUserProfile(token);
  const encodedBody = encodeConnectBody(chatRequest);
  const result = await axios.post(CHAT_ENDPOINT, encodedBody, {
    headers: buildBaseHeaders(token, profile.id, {
      'Content-Length': `${encodedBody.length}`,
    }),
    timeout: 120000,
    validateStatus: () => true,
    responseType: 'stream',
  });
  if (result.status === 401) {
    throw new APIException(EX.API_TOKEN_EXPIRES);
  }
  if (result.status >= 400) {
    throw new APIException(EX.API_REQUEST_FAILED, `[请求kimi失败]: ${result.status}`);
  }
  return result.data;
}

function extractConnectFrames(buffer: Buffer) {
  const frames: Buffer[] = [];
  let offset = 0;
  while (offset + 5 <= buffer.length) {
    const length = buffer.readUInt32BE(offset + 1);
    const end = offset + 5 + length;
    if (end > buffer.length) break;
    frames.push(buffer.subarray(offset + 5, end));
    offset = end;
  }
  return {
    frames,
    remainder: buffer.subarray(offset),
  };
}

function handlePatchEvent(patch: ChatPatchEvent, onText: (text: string, mode: 'set' | 'append') => void, onChatId: (id: string) => void) {
  if (patch.chat?.id) {
    onChatId(patch.chat.id);
  }
  const setText = patch.op === 'set' && patch.mask === 'block.text' && _.isString(patch.block?.text?.content)
    ? patch.block?.text?.content
    : undefined;
  const appendText = patch.op === 'append' && patch.mask === 'block.text.content' && _.isString(patch.block?.text?.content)
    ? patch.block?.text?.content
    : undefined;
  if (_.isString(setText) && setText.length) {
    onText(setText, 'set');
  }
  if (_.isString(appendText) && appendText.length) {
    onText(appendText, 'append');
  }
}

async function receiveStream(model: string, stream: any) {
  return new Promise((resolve, reject) => {
    const data = {
      id: util.uuid(),
      model,
      object: 'chat.completion',
      choices: [
        { index: 0, message: { role: 'assistant', content: '' }, finish_reason: 'stop' }
      ],
      usage: { prompt_tokens: 1, completion_tokens: 1, total_tokens: 2 },
      created: util.unixTimestamp()
    };
    let pending = Buffer.alloc(0);
    stream.on('data', (buffer) => {
      pending = Buffer.concat([pending, Buffer.from(buffer)]);
      const { frames, remainder } = extractConnectFrames(pending);
      pending = remainder;
      for (const frame of frames) {
        const raw = frame.toString('utf8');
        const patch = _.attempt(() => JSON.parse(raw));
        if (_.isError(patch)) continue;
        handlePatchEvent(patch as ChatPatchEvent, (content, mode) => {
          if (mode === 'set') {
            data.choices[0].message.content = content;
          } else {
            data.choices[0].message.content += content;
          }
        }, (id) => {
          data.id = id;
        });
      }
    });
    stream.once('error', reject);
    stream.once('close', () => resolve(data));
    stream.once('end', () => resolve(data));
  });
}

function createTransStream(model: string, stream: any) {
  const created = util.unixTimestamp();
  const transStream = new PassThrough();
  let responseId = util.uuid();
  let pending = Buffer.alloc(0);
  !transStream.closed && transStream.write(`data: ${JSON.stringify({
    id: responseId,
    model,
    object: 'chat.completion.chunk',
    choices: [
      { index: 0, delta: { role: 'assistant', content: '' }, finish_reason: null }
    ],
    created
  })}\n\n`);
  stream.on('data', (buffer) => {
    pending = Buffer.concat([pending, Buffer.from(buffer)]);
    const { frames, remainder } = extractConnectFrames(pending);
    pending = remainder;
    for (const frame of frames) {
      const raw = frame.toString('utf8');
      const patch = _.attempt(() => JSON.parse(raw));
      if (_.isError(patch)) continue;
      handlePatchEvent(patch as ChatPatchEvent, (content) => {
        !transStream.closed && transStream.write(`data: ${JSON.stringify({
          id: responseId,
          model,
          object: 'chat.completion.chunk',
          choices: [
            { index: 0, delta: { content }, finish_reason: null }
          ],
          created
        })}\n\n`);
      }, (id) => {
        responseId = id;
      });
    }
  });
  const finalize = () => {
    !transStream.closed && transStream.write(`data: ${JSON.stringify({
      id: responseId,
      model,
      object: 'chat.completion.chunk',
      choices: [
        { index: 0, delta: {}, finish_reason: 'stop' }
      ],
      usage: { prompt_tokens: 1, completion_tokens: 1, total_tokens: 2 },
      created
    })}\n\n`);
    !transStream.closed && transStream.end('data: [DONE]\n\n');
  };
  stream.once('error', err => {
    logger.error(err);
    finalize();
  });
  stream.once('close', finalize);
  stream.once('end', finalize);
  return transStream;
}

async function createCompletion(model = MODEL_NAME, messages: any[], token: string, useSearch = true, refConvId?: string, retryCount = 0) {
  return (async () => {
    const chatRequest = buildChatRequest(model, messages, useSearch, refConvId);
    const stream = await requestChatStream(chatRequest, token);
    return await receiveStream(model, stream);
  })().catch(async (err) => {
    if (retryCount < MAX_RETRY_COUNT) {
      logger.error(`Chat response error: ${err.message}`);
      logger.warn(`Try again after ${RETRY_DELAY / 1000}s...`);
      await new Promise(resolve => setTimeout(resolve, RETRY_DELAY));
      return createCompletion(model, messages, token, useSearch, refConvId, retryCount + 1);
    }
    throw err;
  });
}

async function createCompletionStream(model = MODEL_NAME, messages: any[], token: string, useSearch = true, refConvId?: string, retryCount = 0) {
  return (async () => {
    const chatRequest = buildChatRequest(model, messages, useSearch, refConvId);
    const stream = await requestChatStream(chatRequest, token);
    return createTransStream(model, stream);
  })().catch(async (err) => {
    if (retryCount < MAX_RETRY_COUNT) {
      logger.error(`Chat response error: ${err.message}`);
      logger.warn(`Try again after ${RETRY_DELAY / 1000}s...`);
      await new Promise(resolve => setTimeout(resolve, RETRY_DELAY));
      return createCompletionStream(model, messages, token, useSearch, refConvId, retryCount + 1);
    }
    throw err;
  });
}

async function getTokenLiveStatus(token: string) {
  try {
    const profile = await getUserProfile(token);
    return !!profile.id;
  }
  catch (err) {
    return false;
  }
}

export default {
  createCompletion,
  createCompletionStream,
  getTokenLiveStatus,
};
