// Run Hermes's bundled Electron installer against a disposable local Git fixture.
const assert = require('node:assert/strict')
const { execFileSync } = require('node:child_process')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const { pathToFileURL } = require('node:url')
const installer = require(path.resolve(process.argv[2]))

async function probe(root) {
  const name = 'secure-memory-status'
  const subdir = 'integrations/' + name
  const source = 'skillsharer/hermes-spmem/' + subdir
  assert.deepEqual(installer.resolvePluginGitUrl(source), {
    gitUrl: 'https://github.com/skillsharer/hermes-spmem.git', subdir
  })
  const repo = path.join(root, 'fixture')
  const target = path.join(root, 'desktop-plugins')
  const git = (...args) => execFileSync('git', args, { cwd: repo, encoding: 'utf8' }).trim()
  for (const file of ['plugin.yaml', '__init__.py', 'desktop/plugin.js']) {
    const dest = path.join(repo, subdir, file)
    fs.mkdirSync(path.dirname(dest), { recursive: true })
    fs.copyFileSync(path.join(__dirname, '..', subdir, file), dest)
  }
  git('init', '-q', '-b', 'main')
  git('add', '.')
  git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', '-c', 'commit.gpgsign=false', 'commit', '-qm', 'fixture')
  const sha = git('rev-parse', 'HEAD')
  const id = pathToFileURL(repo).href + '#' + subdir
  const review = await installer.probePluginRepo('git', id, { ref: sha })
  assert.ok(review.ok, review.error)
  assert.equal(review.sha, sha)
  assert.ok(review.agent && review.desktop)
  assert.equal(review.agentName, name)
  const result = await installer.installDesktopPluginFromGit('git', id, target, { sha })
  assert.ok(result.ok, result.error)
  assert.equal(result.pluginName, name)
  assert.deepEqual(fs.readFileSync(path.join(target, name, 'plugin.js')),
                   fs.readFileSync(path.join(repo, subdir, 'desktop/plugin.js')))
  assert.ok(!fs.existsSync(path.join(target, name, '__init__.py')))
  console.log('Hermes GUI installer detected both components and installed the reviewed Desktop code.')
}

const root = fs.mkdtempSync(path.join(os.tmpdir(), 'lm-install-'))
probe(root).finally(() => fs.rmSync(root, { recursive: true, force: true }))
