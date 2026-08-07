import express from 'express';
import morgan from 'morgan';
import http from 'node:http';
import assert from 'node:assert';
import { dirname } from 'node:path';
import { access, mkdir } from 'node:fs/promises';

import { homepageUrl } from '../common/constants.js';
import logger from './logger.js';
import { isRequestAllowed } from './httpServerUtil.js';
import { QUICK_EXPORT_PRESETS, resolveQuickExportPreset, runQuickExport, parseOptionalNumber } from './quickExport.js';
import type { AppEvent } from './index.js';


export default ({ port, onKeyboardAction, onAwaitAppEvent }: {
  port: number,
  onKeyboardAction: (action: string, args: unknown[]) => Promise<void>,
  onAwaitAppEvent: (eventName: string, signal: AbortSignal) => Promise<AppEvent>,
}) => {
  const app = express();

  // https://expressjs.com/en/resources/middleware/morgan.html
  const morganFormat = ':remote-addr :method :url HTTP/:http-version :status - :response-time ms';
  // https://stackoverflow.com/questions/27906551/node-js-logging-use-morgan-and-winston
  app.use(morgan(morganFormat, {
    stream: { write: (message) => logger.info(message.trim()) },
  }));

  app.use((req, res, next) => {
    const { host, origin } = req.headers;
    if (!isRequestAllowed({ host, origin, port })) {
      logger.warn('Rejecting HTTP API request', { host, origin });
      res.status(403).send('Forbidden: the HTTP API can only be called by programs running on this computer, not from a web browser.');
      return;
    }
    next();
  });

  const apiRouter = express.Router();

  app.get('/', (_req, res) => res.send(`See ${homepageUrl}`));

  app.use('/api', apiRouter);

  apiRouter.post('/action/:action', express.json(), async (req, res) => {
    // eslint-disable-next-line prefer-destructuring
    const action = req.params['action'];
    const parameters = req.body as unknown;
    assert(action != null);
    await onKeyboardAction(action, [parameters]);
    res.end();
  });

  apiRouter.post('/await-event/:eventName', express.json(), async (req, res) => {
    const { eventName } = req.params;
    assert(eventName != null);
    const abortController = new AbortController();
    abortController.signal.addEventListener('abort', () => logger.info('await-event aborted', eventName));
    req.on('close', () => abortController.abort());
    res.json(await onAwaitAppEvent(eventName, abortController.signal));
  });

  // Quick export (lossless copy or re-encode preset), runs directly in the main
  // process with ffmpeg. Synchronous: the response is sent when the export is
  // done (large files can take minutes).
  apiRouter.post('/export', express.json(), async (req, res) => {
    const body = (req.body ?? {}) as {
      inputPath?: unknown,
      outputDir?: unknown,
      preset?: unknown,
      fps?: unknown,
      crf?: unknown,
    };
    const { inputPath, outputDir, preset, fps, crf } = body;

    if (typeof inputPath !== 'string' || inputPath.trim().length === 0) {
      res.status(400).json({ ok: false, error: 'inputPath (string) is required' });
      return;
    }
    if (outputDir != null && typeof outputDir !== 'string') {
      res.status(400).json({ ok: false, error: 'outputDir must be a string when provided' });
      return;
    }
    if (preset != null && typeof preset !== 'string') {
      res.status(400).json({ ok: false, error: 'preset must be a string when provided' });
      return;
    }
    const resolvedPreset = resolveQuickExportPreset(typeof preset === 'string' ? preset : undefined);
    if (resolvedPreset == null) {
      res.status(400).json({ ok: false, error: `Unknown preset. Available: ${Object.keys(QUICK_EXPORT_PRESETS).join(', ')}` });
      return;
    }
    const outDir = typeof outputDir === 'string' && outputDir.trim().length > 0 ? outputDir : dirname(inputPath);
    const fpsOverride = parseOptionalNumber(fps);
    const crfOverride = parseOptionalNumber(crf);
    if ((fps != null && fps !== '' && fpsOverride == null) || (crf != null && crf !== '' && crfOverride == null)) {
      res.status(400).json({ ok: false, error: 'fps/crf must be finite numbers when provided' });
      return;
    }
    if (resolvedPreset.mode === 'copy' && (fpsOverride != null || crfOverride != null)) {
      res.status(400).json({ ok: false, error: 'fps/crf require an encode preset (e.g. h264-24fps), not copy' });
      return;
    }

    try {
      await access(inputPath);
      await mkdir(outDir, { recursive: true });
      const outputPath = await runQuickExport(inputPath, outDir, resolvedPreset, fpsOverride, crfOverride);
      res.json({ ok: true, outputPath });
    } catch (err) {
      logger.error('HTTP /api/export failed', err);
      const message = err instanceof Error ? err.message : String(err);
      res.status(500).json({ ok: false, error: message });
    }
  });

  const server = http.createServer(app);

  server.on('error', (err) => logger.error('http server error', err));

  const startHttpServer = async () => new Promise<void>((resolve, reject) => {
    // force ipv4
    const host = '127.0.0.1';
    server.listen(port, host, () => {
      logger.info('HTTP API listening on', `http://${host}:${port}/`);
      resolve();
    });

    server.once('error', reject);
  });

  return {
    startHttpServer,
  };
};
