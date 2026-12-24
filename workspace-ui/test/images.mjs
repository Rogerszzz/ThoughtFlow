import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { readFile } from 'node:fs/promises'
import { join } from 'node:path'

export async function exerciseImages(page, folder, python) {
  const sel = (s) => page.locator(s)
  const click = (name) => page.getByRole('button', { name, exact: true }).click()
  const source = sel('#source')
  const pane = sel('#vhost .vditor-ir [contenteditable=true]').first()
  const ir = '#vhost .vditor-ir img[src]:visible'
  const reader = '.paper .prose img'
  const note = '图例/实验/波形.md'
  const disk = () => readFile(join(folder, note), 'utf8')
  const local = /!\[[^\]\n]*\]\(\.\.\/\.\.\/attachments\/([a-f0-9]{64}\.png)\)/g
  const pictures = (body) => [...body.matchAll(local)].map((m) => m[1])
  async function visible(selector, count) {
    const images = sel(selector)
    await images.nth(count - 1).waitFor()
    assert.equal(await images.count(), count)
    for (const img of await images.all()) {
      await img.scrollIntoViewIfNeeded()
      await img.evaluate((el) => el.decode())
      assert.ok(await img.evaluate((el) => el.naturalWidth > 0 && el.naturalHeight > 0))
    }
  }

  await click('新建笔记')
  await sel('#name').fill('波形')
  await sel('#folder').fill('图例/实验')
  await click('开始编辑')
  await pane.click()
  await page.keyboard.insertText('前后')
  await page.keyboard.press('ArrowLeft')

  // Exercise Chromium's actual clipboard with a screenshot of this disposable note.
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write'], {
    origin: new URL(page.url()).origin,
  })
  const png = await sel('#editor .edit-title').screenshot()
  await page.evaluate(async (bytes) => {
    const blob = new Blob([new Uint8Array(bytes)], { type: 'image/png' })
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })])
  }, [...png])
  let resume
  const uploading = new Promise((resolve) => (resume = resolve))
  await page.route(
    '**/v2/images/upload',
    async (route) => {
      await uploading
      await route.continue()
    },
    { times: 1 }
  )
  try {
    await page.keyboard.press('ControlOrMeta+v')
    await sel('#dirty').filter({ hasText: '上传' }).waitFor()
    assert.ok(await sel('#editor [data-action=save]').isDisabled())
  } finally {
    resume()
  }
  await visible(ir, 1)
  await click('源码')
  const first = await source.inputValue()
  const [name] = pictures(first)
  assert.ok(name)
  assert.equal(first.replace(local, '*').replace(/\s/g, ''), '前*后')
  await visible('#preview img', 1)

  await source.fill(first + '\n\n左右')
  await source.press('ArrowLeft')
  await source.press('ControlOrMeta+v')
  await visible('#preview img', 2)
  const both = await source.inputValue()
  assert.deepEqual(pictures(both), [name, name])
  assert.equal(both.replace(local, '*').replace(/\s/g, ''), '前*后左*右')
  // The suite's network guard also fails the test if any mode requests this URL.
  const withExternal = '![外链](https://example.invalid/remote.png)\n\n' + both
  await source.fill(withExternal)
  await sel('#preview').getByText(/外链/).waitFor()
  await visible('#preview img', 2)
  await click('即时渲染')
  await visible(ir, 2)
  await click('保存到文件')
  await visible(reader, 2)
  await sel('.paper .prose').getByText(/外链/).waitFor()
  await sel(reader).first().click()
  await visible('#popup.image-view .image-full img', 1)
  await click('关闭')
  const original = await disk()
  assert.ok(original.endsWith(withExternal))
  assert.doesNotMatch(original, /data:image|\/v2\/images\//)

  // Reopening in IR must still work. Only the second reference's caption changes.
  await page.reload()
  await click('编辑笔记')
  await visible(ir, 2)
  await sel(ir).nth(1).click()
  await sel('#image-alt').fill('右侧波形')
  await sel('#image-apply').click()
  await click('保存到文件')
  await sel('.paper img[alt="右侧波形"]').waitFor()
  const changed = await disk()
  const offset = original.lastIndexOf('![')
  assert.equal(
    changed,
    original.slice(0, offset) + '![右侧波形' + original.slice(original.indexOf('](', offset))
  )

  // Select two different files of the same name. Discarding the draft must not alter the note.
  await click('编辑笔记')
  await visible(ir, 2)
  await click('源码')
  await source.fill(both + '\n\n')
  const other = await sel('#editor .switches').screenshot()
  const file = (buffer) => ({ name: '截图.png', mimeType: 'image/png', buffer })
  async function choose(...buffers) {
    const [chooser] = await Promise.all([page.waitForEvent('filechooser'), click('插入图片')])
    await chooser.setFiles(buffers.map(file))
  }
  await choose(png, other)
  await visible('#preview img', 4)
  const all = pictures(await source.inputValue())
  assert.equal(all.length, 4)
  assert.notEqual(all[2], all[3])
  const preview = sel('#preview img')
  await preview.last().click()
  await sel('#image-replace').setInputFiles(file(png))
  await sel('#image-apply').click()
  await sel(`#preview img[src$="${all[3]}"]`).waitFor({ state: 'detached' })
  assert.deepEqual(pictures(await source.inputValue()), [name, name, all[2], all[2]])
  await preview.last().click()
  await sel('#image-remove').click()
  await preview.nth(3).waitFor({ state: 'detached' })
  assert.deepEqual(pictures(await source.inputValue()), [name, name, all[2]])
  const draft = await source.inputValue()
  await choose(png, Buffer.from('incomplete image'))
  await sel('#editor-alert').filter({ hasText: '未插入' }).waitFor()
  assert.equal(await source.inputValue(), draft)
  assert.ok(await sel('#editor [data-action=save]').isEnabled())
  await click('取消编辑')
  await click('放弃修改')
  await sel('#editor').waitFor({ state: 'hidden' })
  assert.equal(await disk(), changed)

  // An exported ZIP is self-contained, contains each used image once and no discarded files.
  const [archive] = await Promise.all([
    page.waitForEvent('download'),
    sel('.paper [data-action=export]').click(),
  ])
  assert.match(archive.suggestedFilename(), /\.zip$/)
  execFileSync(python, [
    '-c',
    `from pathlib import Path
from sys import argv
from zipfile import ZipFile
with ZipFile(argv[1]) as z:
    assert sorted(z.namelist()) == sorted(argv[3:])
    for f in z.namelist():
        assert z.read(f) == (Path(argv[2]) / f).read_bytes()`,
    await archive.path(),
    folder,
    note,
    'attachments/' + name,
  ])
  console.log('Passed: image paste in both modes, preview, caption, batch selection, discard and ZIP')
}
