import {Resvg} from '@resvg/resvg-js';
import {mkdir, readFile, writeFile} from 'node:fs/promises';
import path from 'node:path';

const [svgPath, outPath, sizeArg] = process.argv.slice(2);
if (!svgPath || !outPath) {
  console.error('Usage: node svg-to-png.mjs <input.svg> <output.png> [size]');
  process.exit(1);
}
const size = Number.parseInt(sizeArg ?? '1024', 10);
if (!Number.isInteger(size) || size < 16 || size > 4096) {
  console.error('Size must be a whole number from 16 to 4096.');
  process.exit(1);
}

try {
  const data = await readFile(svgPath);
  const resvg = new Resvg(data, {
    fitTo: {mode: 'width', value: size},
    background: 'rgba(0, 0, 0, 0)',
  });
  const rendered = resvg.render();
  await mkdir(path.dirname(outPath), {recursive: true});
  await writeFile(outPath, rendered.asPng());
} catch (error) {
  console.error(error instanceof Error ? error.message : String(error));
  process.exit(1);
}
