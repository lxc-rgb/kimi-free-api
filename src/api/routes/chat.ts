import _ from 'lodash';

import Request from '@/lib/request/Request.ts';
import Response from '@/lib/response/Response.ts';
import chat from '@/api/controllers/chat.ts';
import environment from '@/lib/environment.ts';

function resolveToken(authorization?: string) {
    const rawToken = _.isString(authorization)
        ? authorization
        : environment.refreshToken;
    if(!_.isString(rawToken) || !rawToken.trim())
        return undefined;
    return rawToken.replace(/^Bearer\s+/i, '').trim();
}

export default {

    prefix: '/v1/chat',

    post: {

        '/completions': async (request: Request) => {
            request
                .validate('body.conversation_id', v => _.isUndefined(v) || _.isString(v))
                .validate('body.messages', _.isArray)
            const token = resolveToken(request.headers.authorization);
            request.validate('headers.authorization', () => _.isString(token));
            const { model, conversation_id: convId, messages, stream, use_search } = request.body;
            if (stream) {
                const stream = await chat.createCompletionStream(model, messages, token as string, use_search, convId);
                return new Response(stream, {
                    type: "text/event-stream"
                });
            }
            else
                return await chat.createCompletion(model, messages, token as string, use_search, convId);
        }

    }

}
