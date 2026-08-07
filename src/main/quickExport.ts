import { join, parse } from 'node:path';
import { unlink } from 'node:fs/promises';
import { runFfmpegWithProgress } from './ffmpeg.js';

// ── Quick export (shared by --auto-export presets, the HTTP API and MCP) ────

export type QuickExportPreset =
  | { mode: 'copy' }
  | { mode: 'encode', encoder: string, crf: number, preset: string, fps?: number, scale?: number, suffix: string };

export const QUICK_EXPORT_PRESETS: Record<string, QuickExportPreset> = {
  copy: { mode: 'copy' },
  h264: { mode: 'encode', encoder: 'libx264', crf: 18, preset: 'fast', suffix: 'h264' },
  'h264-24fps': { mode: 'encode', encoder: 'libx264', crf: 18, preset: 'fast', fps: 24, suffix: '24fps' },
  'h264-720p-24fps': { mode: 'encode', encoder: 'libx264', crf: 18, preset: 'fast', fps: 24, scale: 720, suffix: '720p-24fps' },
};

export function resolveQuickExportPreset(name: string | undefined): QuickExportPreset | undefined {
  return QUICK_EXPORT_PRESETS[name ?? 'copy'];
}

/**
 * Run a quick export directly in the main process with ffmpeg.
 * - copy:  lossless stream copy of all streams, keeps the original container
 * - encode: re-encode video (h264 etc.), optional -r fps / -vf scale, audio &
 *   subtitles copied, always outputs .mp4
 * Returns the output path. Throws on failure (partial output is removed).
 */
export async function runQuickExport(
  inputPath: string,
  outDir: string,
  preset: QuickExportPreset,
  fpsOverride?: number,
  crfOverride?: number,
): Promise<string> {
  const parsedPath = parse(inputPath);
  const ext = preset.mode === 'copy' ? parsedPath.ext : '.mp4';
  const outPath = join(outDir, `${parsedPath.name}-${preset.mode === 'copy' ? 'export' : preset.suffix}${ext}`);

  const fps = preset.mode === 'encode' ? (fpsOverride ?? preset.fps) : undefined;
  const args = [
    '-y', '-i', inputPath,
    ...(preset.mode === 'copy'
      ? ['-map', '0', '-c', 'copy']
      : ['-map', '0:v:0', '-map', '0:a?', '-map', '0:s?', '-c:a', 'copy', '-c:s', 'copy', '-c:v', preset.encoder, '-preset', preset.preset, '-crf', String(crfOverride ?? preset.crf), '-pix_fmt', 'yuv420p', '-movflags', '+faststart']),
    ...(fps != null ? ['-r', String(fps)] : []),
    ...(preset.mode === 'encode' && preset.scale != null ? ['-vf', `scale=-2:${preset.scale}`] : []),
    outPath,
  ];

  try {
    await runFfmpegWithProgress({ ffmpegArgs: args, duration: undefined, onProgress: () => undefined });
    return outPath;
  } catch (err) {
    // Remove the partially written output file
    unlink(outPath).catch(() => undefined);
    throw err;
  }
}
