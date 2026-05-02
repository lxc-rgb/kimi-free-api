import path from 'path';

import fs from 'fs-extra';
import minimist from 'minimist';
import _ from 'lodash';
import dotenv from 'dotenv';

dotenv.config();

const cmdArgs = minimist(process.argv.slice(2));  //获取命令行参数
const envVars = process.env;  //获取环境变量

class Environment {

    /** 命令行参数 */
    cmdArgs: any;
    /** 环境变量 */
    envVars: any;
    /** 环境名称 */
    env?: string;
    /** 服务名称 */
    name?: string;
    /** 服务地址 */
    host?: string;
    /** 服务端口 */
    port?: number;
    /** 默认access token */
    refreshToken?: string;
    /** Kimi Cookie */
    kimiCookie?: string;
    /** Kimi Device ID */
    kimiDeviceId?: string;
    /** Kimi Session ID */
    kimiSessionId?: string;
    /** Kimi Referer */
    kimiReferer?: string;
    /** 包参数 */
    package: any;

    constructor(options: any = {}) {
        const { cmdArgs, envVars, package: _package } = options;
        this.cmdArgs = cmdArgs;
        this.envVars = envVars;
        this.env = _.defaultTo(cmdArgs.env || envVars.SERVER_ENV, 'dev');
        this.name = cmdArgs.name || envVars.SERVER_NAME || undefined;
        this.host = cmdArgs.host || envVars.SERVER_HOST || undefined;
        this.port = Number(cmdArgs.port || envVars.SERVER_PORT) ? Number(cmdArgs.port || envVars.SERVER_PORT) : undefined;
        this.refreshToken = normalizeAccessToken(cmdArgs.refreshToken || envVars.REFRESH_TOKEN || envVars.REFRESF_TOKEN);
        this.kimiCookie = normalizeOptionalString(cmdArgs.kimiCookie || envVars.KIMI_COOKIE);
        this.kimiDeviceId = normalizeOptionalString(cmdArgs.kimiDeviceId || envVars.KIMI_DEVICE_ID);
        this.kimiSessionId = normalizeOptionalString(cmdArgs.kimiSessionId || envVars.KIMI_SESSION_ID);
        this.kimiReferer = normalizeOptionalString(cmdArgs.kimiReferer || envVars.KIMI_REFERER);
        this.package = _package;
    }

}

function normalizeAccessToken(value?: string) {
    if(!_.isString(value)) return undefined;
    const token = value.trim();
    if(!token) return undefined;
    return token.replace(/^Bearer\s+/i, '');
}

function normalizeOptionalString(value?: string) {
    if(!_.isString(value)) return undefined;
    const text = value.trim();
    return text || undefined;
}

export default new Environment({
    cmdArgs,
    envVars,
    package: JSON.parse(fs.readFileSync(path.join(path.resolve(), "package.json")).toString())
});
