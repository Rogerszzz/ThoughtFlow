import assert from 'node:assert/strict'
import { access, mkdir, readFile, rename, unlink, writeFile } from 'node:fs/promises'
import { join } from 'node:path'

export async function exerciseTrash(page, folder) {
  const viewport = page.viewportSize()
  const phone = { width: 390, height: 844 }
  const sel = (s) => page.locator(s)
  const action = (name) => sel(`[data-action="${name}"]`).click()
  const sidebar = async (name) => {
    if (page.viewportSize().width === phone.width) await sel('#topbar [data-action=menu]').click()
    await sel(`#rail [data-action="${name}"]`).click()
  }
  const dialog = sel('#popup[open]')
  const item = (path) => dialog.locator('.trash-row').filter({ hasText: path })
  const closed = () => dialog.waitFor({ state: 'hidden' })
  const close = async () => {
    await page.keyboard.press('Escape')
    await closed()
  }
  const request = async (route, button) => {
    const [response] = await Promise.all([page.waitForResponse('**/v2/trash/' + route), button.click()])
    assert.equal(response.status(), 200, route)
    return response.json()
  }
  const confirm = async () => {
    const { id } = await request('move', dialog.locator('#trash-confirm'))
    await closed()
    await sel('.home').waitFor()
    return join(folder, '.thoughtflow-trash', id)
  }
  const restore = async (path, conflict = false) => {
    await sidebar('trash')
    await item(path).locator('[data-trash-restore]').click()
    if (conflict) {
      await dialog.locator('.form-error').filter({ hasText: /\S/ }).waitFor()
    } else {
      await dialog.getByText('回收站为空。').waitFor()
      await close()
    }
  }
  const missing = (path) => assert.rejects(access(path), { code: 'ENOENT' })
  const fits = async () => {
    assert.ok(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth))
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), phone.width)
  }

  // The old bookmark opens home. Both controls live in the sidebar on every page.
  await page.goto(new URL('#library', page.url()).href)
  await page.waitForURL('**/#home')
  await sel('.home').waitFor()
  assert.equal(await sel('[data-action=library]').count(), 0)
  assert.doesNotMatch(await sel('#rail').innerText(), /全部笔记/)
  await sel('#rail [data-action=manage-folders]').waitFor()
  await sel('#rail [data-action=trash]').waitFor()

  // Use the note approved and merged by exerciseReviews. The approval must survive deletion.
  const approved = '振动/模态测试.md'
  const file = join(folder, approved)
  const original = await readFile(file)
  const row = sel(`.listing .row[title="${approved}"]`)
  const openApproved = async () => {
    await sel('#rail [data-dir="振动"]').click()
    await row.click()
    await sel('.paper h1:text-is("模态测试")').waitFor()
  }
  await openApproved()
  const noteHash = new URL(page.url()).hash
  await page.setViewportSize(phone)
  await action('delete-note')
  await dialog.locator('.trash-path').filter({ hasText: approved }).waitFor()
  await fits()
  await dialog.locator('#trash-cancel').click()
  await closed()
  assert.deepEqual(await readFile(file), original)
  await page.setViewportSize(viewport)
  await action('delete-note')
  await confirm()
  await missing(file)
  await sel('#rail [data-dir="振动"]').waitFor({ state: 'detached' })
  await action('search')
  await sel('#query').fill('模态测试')
  await sel('#matches .empty').waitFor()
  await close()
  await action('review')
  await sel('[data-state=approved]').click()
  await sel('.rv-row').filter({ hasText: '合并实验' }).click()
  await dialog.locator('.rv-dialog').waitFor()
  assert.equal(await dialog.locator('button[data-note]').count(), 0)
  await close()
  await page.reload()
  await restore(approved)
  await openApproved()
  assert.equal(new URL(page.url()).hash, noteHash)
  assert.deepEqual(await readFile(file), original)

  const tree = join(folder, '批量')
  const nested = join(tree, '子层', '二级.md')
  const text = join(tree, '说明.txt')
  const adjacent = join(folder, '批量备份', '三级.md')
  await mkdir(join(tree, '子层'), { recursive: true })
  await mkdir(join(folder, '批量备份'))
  await mkdir(join(folder, '空目录'))
  await writeFile(join(tree, '一级.md'), '[[二级]]')
  await writeFile(nested, '待删除')
  await writeFile(text, '保留其他文件')
  await writeFile(adjacent, '[[二级]]')
  await action('refresh')
  await sel('[data-dir="批量"]').click()
  await sel('.listing .row[title="批量/一级.md"]').waitFor()
  const oldNested = await readFile(nested)
  const untouched = await readFile(adjacent)
  await page.setViewportSize(phone)
  const { notes, folders, other } = await request('preview', sel('[data-action=delete-folder]'))
  assert.deepEqual([notes, folders, other], [2, 1, 1])
  await dialog.locator('.trash-counts').filter({ hasText: /2 篇笔记.*1 个子文件夹.*1 个其他文件/ }).waitFor()
  await fits()
  await confirm()
  await missing(tree)
  assert.deepEqual(await readFile(adjacent), untouched)
  await sel('[data-dir="批量/子层"]').waitFor({ state: 'detached' })
  assert.equal(await sel('[data-dir="批量备份"]').count(), 1)

  // A newly created folder at the original path must not be silently merged or overwritten.
  await mkdir(tree)
  await writeFile(text, '新内容')
  await restore('批量', true)
  await fits()
  assert.equal(await readFile(text, 'utf8'), '新内容')
  await missing(nested)
  await close()
  await rename(tree, join(folder, '另存'))
  await restore('批量')
  await sel('#rail [data-dir="批量/子层"]').waitFor({ state: 'attached' })
  assert.deepEqual(await readFile(nested), oldNested)
  assert.equal(await readFile(text, 'utf8'), '保留其他文件')

  const removeEmpty = async () => {
    await sidebar('manage-folders')
    await item('空目录').locator('[data-trash-delete]').click()
    await dialog.locator('.trash-path').filter({ hasText: '空目录' }).waitFor()
    await fits()
    return confirm()
  }
  await removeEmpty()
  await missing(join(folder, '空目录'))
  await restore('空目录')
  await access(join(folder, '空目录'))

  // Stage three records in the disposable vault. Verify data as well as list visibility.
  const emptySlot = await removeEmpty()
  await sidebar('manage-folders')
  await dialog.locator('[data-dir="批量"]').click()
  await action('delete-folder')
  const treeSlot = await confirm()
  const savedChild = join(treeSlot, 'data', '子层', '二级.md')
  const savedText = join(treeSlot, 'data', '说明.txt')
  await page.setViewportSize(viewport)
  await openApproved()
  await action('delete-note')
  const noteSlot = await confirm()
  await missing(file)
  await missing(tree)

  const preview = async (button, counts) => {
    const scope = await request('purge-preview', button)
    assert.deepEqual([scope.items, scope.notes, scope.folders, scope.other], counts)
    await dialog.locator('#purge-confirm').waitFor()
    assert.equal(await page.evaluate(() => document.activeElement.id), 'purge-cancel')
    assert.equal(
      await dialog.locator('.trash-counts').innerText(),
      `${scope.notes} 篇笔记 · ${scope.folders} 个文件夹 · ${scope.other} 个其他文件`
    )
    if (scope.items > 1) assert.ok((await dialog.innerText()).includes('全部 ' + scope.items + ' 项'))
    assert.match(await dialog.innerText(), /实际文件/)
    assert.match(await dialog.innerText(), /无法|不可/)
    await fits()
  }
  // Never offer to empty an incomplete list of on-disk entries.
  const unexpected = join(folder, '.thoughtflow-trash', 'unknown.txt')
  await writeFile(unexpected, '未识别的文件')
  const clear = dialog.locator('#trash-clear')
  await sidebar('trash')
  await dialog.locator('.trash-warning').filter({ hasText: '暂停清空' }).waitFor()
  assert.ok(await clear.isDisabled())
  await close()
  await unlink(unexpected)
  await page.setViewportSize(phone)
  await sidebar('trash')
  const purgeOne = item(approved).locator('[data-trash-purge]')
  await purgeOne.waitFor()
  await fits()
  assert.equal(await dialog.locator('.trash-row').count(), 3)
  await preview(purgeOne, [1, 1, 0, 0])
  assert.ok((await dialog.innerText()).includes(approved))
  await dialog.locator('#purge-cancel').click()
  await purgeOne.waitFor()
  assert.deepEqual(await readFile(join(noteSlot, 'data')), original)
  await preview(purgeOne, [1, 1, 0, 0])
  const purge = () => request('purge', dialog.locator('#purge-confirm'))
  assert.equal((await purge()).removed, 1)
  await missing(noteSlot)
  await clear.waitFor()
  assert.equal(await dialog.locator('.trash-row').count(), 2)
  assert.equal(await item(approved).count(), 0)

  // Filtering to one item never narrows "empty trash". The preview must count both.
  await dialog.locator('input[type=search]').fill('空目录')
  assert.equal(await dialog.locator('.trash-row').count(), 1)
  await preview(clear, [2, 2, 3, 1])
  await dialog.locator('#purge-cancel').click()
  await clear.waitFor()
  assert.deepEqual(await readFile(savedChild), oldNested)
  assert.equal(await readFile(savedText, 'utf8'), '保留其他文件')
  await access(join(emptySlot, 'data'))
  await preview(clear, [2, 2, 3, 1])
  assert.equal((await purge()).removed, 2)
  await dialog.getByText('回收站为空。').waitFor()
  await missing(treeSlot)
  await missing(emptySlot)
  await missing(savedChild)
  await missing(savedText)
  assert.deepEqual(await readFile(adjacent), untouched)
  await close()
  await page.setViewportSize(viewport)
  console.log('Passed: sidebar, approved note, restore, conflict, mobile, purge and filtered clear on disk')
}
