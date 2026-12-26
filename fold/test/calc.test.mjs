import { test } from 'node:test'
import assert from 'node:assert/strict'
import { sheet, extractSheet } from '../app/calc.mjs'

const rows = (result) => Object.fromEntries(result.outputs.map(({ name, value }) => [name, value]))

test('改变共同等待条件，重新计算后还可以从源文本独立复算', () => {
  const source = '等待 = 0\n甲 = max(80 + 35, 等待)\n乙 = max(95 + 8, 等待)'
  const before = sheet(source)
  assert.deepEqual(before.inputs, [{ name: '等待', value: 0, expr: '0' }])
  assert.equal(before.outputs[0].expr, 'max(80 + 35, 等待)')
  assert.deepEqual(rows(before), { 甲: 115, 乙: 103 })
  const after = sheet(source, { 等待: 120 })
  assert.deepEqual(rows(after), { 甲: 120, 乙: 120 })
  assert.equal(after.source, source.replace('等待 = 0', '等待 = 120'))
  assert.deepEqual(sheet(after.source), after)
  assert.equal(before.source, source)
})

test('陌生算例中只把数字字面量作为参数，支持连续依赖、中文标点和科学计数法', () => {
  const source = [
    '外径＝5.5  # 单位 mm',
    '内径 = +.5',
    'π = 3.14159',
    '误差 = − 3e-2',
    '环面积_1 = π × （外径＾2 － 内径^2）÷ 4',
    '半径 = sqrt（max（0，环面积_1 ÷ π））',
    '上限 = 半径 ＋ abs(误差)',
    '规格B2 = min(上限, 3, 4)',
    '备份 = 规格B2',
    '零点 = (0)',
  ].join('\n')
  const result = sheet(source)
  assert.deepEqual(
    result.inputs.map((item) => item.value),
    [5.5, 0.5, 3.14159, -0.03]
  )
  const expected = Math.sqrt(7.5) + 0.03
  assert.deepEqual(rows(result), {
    环面积_1: 3.14159 * 7.5,
    半径: Math.sqrt(7.5),
    上限: expected,
    规格B2: expected,
    备份: expected,
    零点: 0,
  })
  const changed = sheet(source, { 内径: 1.25e-7, 误差: -1e22, 外径: 6 })
  assert.deepEqual(rows(changed).备份, 3)
  assert.deepEqual(sheet(changed.source), changed)
})

test('保留 BOM、原有换行、注释、无改动参数和缩进', () => {
  const source = '\uFEFF# 项目 7\r\n  时长  ＝  +01.00 \t# = 1\r\n\r\n轮数 = 7\r总时长 = 时长 * 轮数\n'
  assert.equal(sheet(source).source, source)
  assert.equal(sheet(source, { 时长: 1 }).source, source)
  const result = sheet(source, { 时长: -2.5, 轮数: 8 })
  assert.equal(result.source, source.replace('+01.00', '-2.5').replace('轮数 = 7', '轮数 = 8'))
  assert.deepEqual(rows(result), { 总时长: -20 })
  assert.deepEqual(sheet(result.source), result)
})

test('幂运算右结合，一元符号优先级和四则运算顺序符合数学习惯', () => {
  const formulas = {
    '2+3*4': 14,
    '(2+3)*4': 20,
    '2^3^2': 512,
    '-2^2': -4,
    '(-2)^2': 4,
    '2^-2': 0.25,
    '-2^-2': -0.25,
    '2^-2^2': 1 / 16,
    '1--2': 3,
    '4 / 2 / 2': 1,
    '3 - 2 - 1': 0,
    '1.5e2 / .75': 200,
    '3. * 2': 6,
    'min(max(2, -2), sqrt(abs(-9)))': 2,
    '3＋（＋2）＊4／2': 7,
  }
  for (const [expr, expected] of Object.entries(formulas)) {
    assert.equal(sheet('x = ' + expr).outputs[0].value, expected, expr)
  }
  assert.equal(sheet('x = -0').inputs[0].value, 0)
})

test('不接受脚本、属性访问、原型名、重复定义、前向引用和不完整表达式', () => {
  for (const source of [
    '__proto__ = 1',
    'constructor = 1',
    'toString = 1',
    'prototype = 1',
    'hasOwnProperty = 3',
    'max = 2',
    'NaN = 5',
    'Infinity = 2',
    '1x = 0',
    'x = 1\nx = 2',
    'x = y\ny = 2',
    'x = 1 # ok\ny = 2; alert(1)',
    'x = process.exit()',
    'x = this.constructor',
    'x = globalThis["Math"]',
    'x = Math.min(1, 2)',
    'x = constructor(1)',
    'x = 1 +',
    'x = ',
    'x = ()',
    'x = 3(2)',
    'x = 2 + (3',
    'x = 1 2',
    'x = 2=1',
    'x = 1e',
    'x = 0x10',
    'x = .',
    'x = 2**3',
    'x = 1 % 3',
    'x = max()',
    'x = min(1,)',
    'x = sqrt(4, 1)',
    'x = abs(1, 2)',
    'x = sin(1)',
    'x = max(,1)',
    'x = 1 / 0',
    'x = 1/(1 - 1)',
    'x = sqrt(-1)',
    'x = 1e500',
    'x = 10^500',
    'x = (-1)^0.5',
    'x = min(1, 10^500)',
    'x = (1e308 * 2) / 2',
  ])
    assert.throws(() => sheet(source), /第 [12] 行：.*[\u4e00-\u9fff]/, source)
  assert.throws(() => sheet('\n# 说明\n甲 = 3\n乙 = 甲/0'), /第 4 行：除数不能为零/)
  for (const source of [null, 7, '', '   ', '# 没有算式']) assert.throws(() => sheet(source), /算式/)
})

test('覆盖值只来自自己的数值字段，不能覆盖公式或未知参数', () => {
  const source = 'x = 2\ny = 1 / x'
  for (const overrides of [
    { y: 1 },
    { z: 1 },
    { x: '1' },
    { x: 0 },
    { x: NaN },
    { x: -Infinity },
    { x: null },
    JSON.parse('{"__proto__":1}'),
    { constructor: 4 },
    [],
    null,
    5,
  ])
    assert.throws(() => sheet(source, overrides), /[\u4e00-\u9fff]/)
  assert.equal(rows(sheet(source, Object.create({ x: 0 }))).y, 0.5)
  const trap = {
    get x() {
      throw new Error('unexpected getter')
    },
  }
  assert.throws(() => sheet(source, trap), /有限数值/)
})

test('限制文本长度、行数、标识符长度、单行复杂度和递归深度', () => {
  assert.throws(() => sheet('x = 1 #' + '文'.repeat(16384)), /字符/)
  assert.throws(() => sheet('x = 1' + '\n'.repeat(160)), /行/)
  assert.throws(() => sheet('x'.repeat(65) + ' = 1'), /变量名/)
  assert.throws(() => sheet('x = ' + '1 + '.repeat(256) + '1'), /算式太长/)
  for (const expr of [
    '('.repeat(33) + '1' + ')'.repeat(33),
    '2^'.repeat(33) + '1',
    '-'.repeat(33) + '1',
    'abs('.repeat(33) + '1' + ')'.repeat(33),
  ]) {
    assert.throws(() => sheet('x = ' + expr), /嵌套太深/)
  }
})

test('提取第一段完整的 calc 围栏，排除其他语言、内嵌示例和未闭合片段', () => {
  const tick = '\x60\x60\x60'
  const block = [tick + 'calc', 'x = 5', 'y = x * 2', tick].join('\r\n')
  assert.equal(extractSheet('介绍\n' + block + '\n~~~calc\nx=7\n~~~'), 'x = 5\ny = x * 2')
  assert.equal(extractSheet('  ~~~ CALC\n  长度 = 3\n  ~~~~~'), '长度 = 3')
  assert.equal(
    extractSheet([tick + '\x60md', block, tick + '\x60', '~~~calc', 'y=8', '~~~'].join('\n')),
    'y=8'
  )
  for (const text of [
    null,
    '',
    'x = 1',
    '~~~calculator\nx = 3\n~~~',
    '~~~calc\nx = 4',
    '~~~js\nx = 4\n~~~',
    '    ~~~calc\nx = 4\n    ~~~',
    '~~~~calc\nx = 4\n~~~',
    '~~~calc\nx = 4\n' + tick,
  ])
    assert.equal(extractSheet(text), '')
})
