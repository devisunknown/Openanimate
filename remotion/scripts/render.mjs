import {bundle} from '@remotion/bundler';
import {renderMedia, selectComposition} from '@remotion/renderer';
import {copyFile, mkdir, mkdtemp, readFile, rm, stat} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const remotionDir = path.resolve(scriptDir, '..');
const defaultCompositionId = 'OpenAnimate';

function parseArgs(argv) {
  const args = {};
  for (let index = 0; index < argv.length; index += 1) {
    const key = argv[index];
    if (!key.startsWith('--')) {
      throw new Error(`Unexpected argument ${key}.`);
    }
    const value = argv[index + 1];
    if (value === undefined || value.startsWith('--')) {
      throw new Error(`Argument ${key} needs a value.`);
    }
    args[key.slice(2)] = value;
    index += 1;
  }
  return args;
}

function resolveAsset(projectRoot, src) {
  if (typeof src !== 'string' || src.length === 0) {
    throw new Error('A layer has no source file.');
  }
  if (path.isAbsolute(src) || src.includes('\\')) {
    throw new Error(`Asset path ${src} must be relative to the project folder.`);
  }
  const relative = path.posix.normalize(src);
  if (relative === '..' || relative.startsWith('../')) {
    throw new Error(`Asset path ${src} points outside the project folder.`);
  }
  const full = path.resolve(projectRoot, relative);
  const rootWithSep = projectRoot.endsWith(path.sep) ? projectRoot : projectRoot + path.sep;
  if (!full.startsWith(rootWithSep)) {
    throw new Error(`Asset path ${src} points outside the project folder.`);
  }
  return {relative, full};
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  for (const required of ['props', 'project-root', 'output']) {
    if (!args[required]) {
      throw new Error(`Missing required argument --${required}.`);
    }
  }
  const projectRoot = path.resolve(args['project-root']);
  const output = path.resolve(args.output);
  const propsPath = path.resolve(args.props);
  const compositionId = args.composition ?? defaultCompositionId;
  const inputProps = JSON.parse(await readFile(propsPath, 'utf8'));
  const edit = inputProps.edit ?? {};
  const layers = Array.isArray(edit.layers) ? edit.layers : [];
  const workDir = await mkdtemp(path.join(tmpdir(), 'openanimate-remotion-'));

  try {
    const publicDir = path.join(workDir, 'public');
    await mkdir(publicDir, {recursive: true});
    const copied = new Set();
    for (const layer of layers) {
      if (typeof layer.src !== 'string' || layer.src.length === 0) {
        continue;
      }
      const {relative, full} = resolveAsset(projectRoot, layer.src);
      if (copied.has(relative)) {
        continue;
      }
      const info = await stat(full).catch(() => null);
      if (!info || !info.isFile()) {
        throw new Error(`Asset file ${relative} is missing from the project folder.`);
      }
      const target = path.join(publicDir, relative);
      await mkdir(path.dirname(target), {recursive: true});
      await copyFile(full, target);
      copied.add(relative);
    }

    const bundleDir = path.join(workDir, 'bundle');
    await bundle({
      entryPoint: path.join(remotionDir, 'src', 'index.ts'),
      outDir: bundleDir,
      publicDir,
      rootDir: remotionDir,
    });

    const composition = await selectComposition({
      serveUrl: bundleDir,
      id: compositionId,
      inputProps,
    });
    await renderMedia({
      composition,
      serveUrl: bundleDir,
      codec: 'h264',
      audioCodec: 'aac',
      pixelFormat: 'yuv420p',
      outputLocation: output,
      inputProps,
      logLevel: 'error',
      onProgress: () => undefined,
    });

    const info = await stat(output);
    process.stdout.write(
      JSON.stringify({ok: true, bytes: info.size, frames: composition.durationInFrames}) + '\n',
    );
  } finally {
    await rm(workDir, {recursive: true, force: true});
  }
}

main().catch((error) => {
  const message = error instanceof Error ? error.message : String(error);
  console.error(message);
  process.exit(1);
});
