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
  const url = 'https://github.com/skillsharer/hermes-spmem'
  const folder = url + '/tree/main/' + subdir
  for (const id of [folder, source]) {
    assert.deepEqual(installer.resolvePluginGitUrl(id), { gitUrl: url + '.git', subdir })
  }
  const repo = path.join(root, 'fixture.git')
  const git = (...args) => execFileSync('git', args, { cwd: repo, encoding: 'utf8' }).trim()
  for (const file of ['plugin.yaml', '__init__.py', 'desktop/plugin.js']) {
    const dest = path.join(repo, subdir, file)
    fs.mkdirSync(path.dirname(dest), { recursive: true })
    const original = path.join(__dirname, '..', subdir, file)
    const published = path.join(__dirname, '..', file)
    assert.deepEqual(fs.readFileSync(published), fs.readFileSync(original))
    fs.mkdirSync(path.dirname(path.join(repo, file)), { recursive: true })
    fs.copyFileSync(published, path.join(repo, file))
    fs.copyFileSync(original, dest)
  }
  git('init', '-q', '-b', 'main')
  git('add', '.')
  git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', '-c', 'commit.gpgsign=false', 'commit', '-qm', 'fixture')
  const local = pathToFileURL(repo).href
  // Exercise the real URL parser and clone path without contacting GitHub.
  process.env.GIT_CONFIG_COUNT = '1'
  process.env.GIT_CONFIG_KEY_0 = 'url.' + local + '.insteadOf'
  process.env.GIT_CONFIG_VALUE_0 = url + '.git'
  process.env.GIT_ALLOW_PROTOCOL = 'file'
  const sha = git('rev-parse', 'HEAD')
  for (const [index, id] of [url, folder, source].entries()) {
    process.env.GIT_CONFIG_VALUE_0 = installer.resolvePluginGitUrl(id).gitUrl
    const target = path.join(root, 'install-' + index)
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
  }
  console.log('Hermes GUI installer detected both components and installed the reviewed Desktop code.')
}

const root = fs.mkdtempSync(path.join(os.tmpdir(), 'lm-install-'))
probe(root).finally(() => fs.rmSync(root, { recursive: true, force: true }))
