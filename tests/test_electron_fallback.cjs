const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');

const fallback = require(path.join(__dirname, '..', 'electron', 'local_fallback.js'));

test('normalizeVideoUrl supports Facebook and all existing platforms cleanly', () => {
  assert.equal(
    fallback.normalizeVideoUrl('https://m.facebook.com/watch/?v=123456&ref=share'),
    'https://www.facebook.com/watch/?v=123456'
  );
  assert.equal(
    fallback.normalizeVideoUrl('https://fb.watch/mySlug/'),
    'https://fb.watch/mySlug/'
  );
  assert.equal(fallback.detectPlatform('https://www.facebook.com/reel/456'), 'Facebook');
  assert.equal(fallback.detectPlatform('https://x.com/user/status/1/video/2'), 'X');
  assert.equal(fallback.normalizeVideoUrl('http://www.facebook.com/reel/456'), null);
});

test('isPathInsideDir strictly blocks path traversal outside Downloads/Akis', () => {
  const dir = fallback.getDownloadDir(path.join(os.tmpdir(), 'Downloads'));
  assert.equal(fallback.isPathInsideDir(path.join(dir, 'video.mp4'), dir), true);
  assert.equal(fallback.isPathInsideDir(path.join(dir, '..', 'evil.exe'), dir), false);
  assert.equal(fallback.isPathInsideDir(dir, dir), false);
});

test('buildYtDlpArgs constructs safe argv without shell expansion', () => {
  const args = fallback.buildYtDlpArgs({
    url: 'https://x.com/user/status/123',
    outputTemplate: 'C:\\Users\\test\\Downloads\\Linkten\\clip.%(ext)s',
    mode: 'video',
    quality: 720,
    videoIndex: 2,
    ffmpegLocation: 'C:\\ffmpeg\\bin\\ffmpeg.exe'
  });
  assert.ok(args.includes('--no-config'));
  assert.equal(args[args.indexOf('--playlist-items') + 1], '2');
  assert.equal(args[args.indexOf('--merge-output-format') + 1], 'mp4');
  assert.equal(args[args.indexOf('--') + 1], 'https://x.com/user/status/123');

  // Video without ffmpeg falls back to single progressive MP4
  const noFfmpegVideo = fallback.buildYtDlpArgs({
    url: 'https://x.com/user/status/123',
    outputTemplate: 'out.%(ext)s',
    mode: 'video',
    quality: 'best',
    ffmpegLocation: null
  });
  assert.equal(noFfmpegVideo[noFfmpegVideo.indexOf('-f') + 1], 'b[ext=mp4]/b');

  // Audio mode without ffmpeg throws clear guidance
  assert.throws(
    () =>
      fallback.buildYtDlpArgs({
        url: 'https://youtu.be/jNQXAC9IVRw',
        outputTemplate: 'out.%(ext)s',
        mode: 'audio',
        quality: 192,
        ffmpegLocation: null
      }),
    /FFmpeg/
  );
});

test('parseYtDlpLine parses progress percentages, speed, merger states, and final path', () => {
  const prog = fallback.parseYtDlpLine('AKIS_PROG| 42.5%|5242880|10485760||1048576');
  assert.equal(prog.type, 'progress');
  assert.equal(Math.round(prog.progress), 43);
  assert.ok(prog.details.includes('5.0 / 10.0 MB'));
  assert.ok(prog.details.includes('1.0 MB/sn'));

  const merger = fallback.parseYtDlpLine('[Merger] Merging formats into "clip.mp4"');
  assert.equal(merger.statusText, 'Ses ve video birleştiriliyor…');

  const file = fallback.parseYtDlpLine('AKIS_FILE|C:\\Downloads\\Linkten\\clip.mp4');
  assert.deepEqual(file, { type: 'file', filePath: 'C:\\Downloads\\Linkten\\clip.mp4' });
});

test('ensureYtDlpBinary verifies SHA256 digest before installing binary', async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'akis-electron-test-'));
  try {
    const asset = fallback.ytDlpAssetName(process.platform, process.arch);
    const fakePayload = Buffer.alloc(150 * 1024, 0x41);
    const validSha = crypto.createHash('sha256').update(fakePayload).digest('hex');

    // PATH'i izole et: CI, yt-dlp'yi Python ortamina kurdugu icin PATH'te
    // bulunabilir ve indirme/dogrulama yolunu tamamen atlatirdi.
    const emptyBinDir = fs.mkdtempSync(path.join(os.tmpdir(), 'akis-electron-valid-'));
    const origPath = process.env.PATH;
    process.env.PATH = emptyBinDir;
    try {
      // Reject tampered digest
      await assert.rejects(
        () =>
          fallback.ensureYtDlpBinary({
            userDataDir: tmpDir,
            fetchImpl: async (url) => ({
              ok: true,
              status: 200,
              text: async () => `${'0'.repeat(64)}  ${asset}\n`,
              arrayBuffer: async () => fakePayload
            })
          }),
        /SHA-256/
      );

      // Accept valid digest cleanly without touching host PATH
      const binPath = await fallback.ensureYtDlpBinary({
        userDataDir: emptyBinDir,
        fetchImpl: async (url) => ({
          ok: true,
          status: 200,
          text: async () => `${validSha}  ${asset}\n`,
          arrayBuffer: async () => fakePayload
        })
      });
      assert.equal(path.basename(binPath), asset);
      assert.equal(fs.existsSync(binPath), true);
    } finally {
      process.env.PATH = origPath;
      fs.rmSync(emptyBinDir, { recursive: true, force: true });
    }
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});
