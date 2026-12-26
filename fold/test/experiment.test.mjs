import { test } from 'node:test'
import assert from 'node:assert/strict'
import { sweep, scaleFor, unitOf, parameterUnit, singleChange } from '../app/experiment.mjs'
test('按用户算式和参数范围找比较关系变化的采样点，无预设大小偏好', () => {
  const code = '# 单位：ms\n等待 = 0\n甲 = max(80 + 35, 等待)\n乙 = max(95 + 8, 等待)'
  const { min, max, sweepStep } = scaleFor(0, 120)
  const result = sweep(code, {}, '等待', min, max, sweepStep)
  assert.deepEqual(
    result.switches[0].map((x) => [x.value, x.relation]),
    [
      [114, '>'],
      [115, '='],
    ]
  )
  assert.equal(unitOf(code), 'ms')
  const other = '速度 = 1\n一 = 3 * 速度\n二 = 6 + 速度'
  const scan = sweep(other, {}, '速度', 1, 6, 1)
  assert.deepEqual(
    scan.switches.map(([a, b]) => [a.relation, b.relation]),
    [
      ['<', '='],
      ['=', '>'],
    ]
  )
  assert.equal(unitOf(other), '')
  const annotated = '# 结果单位：元\n批量 = 100 # 单位：件\n固定 = 5\n成本 = 固定 + 2 * 批量'
  assert.equal(parameterUnit(annotated, '批量'), '件')
  assert.equal(parameterUnit(annotated, '固定'), '')
  assert.equal(unitOf(annotated), '元')
})
test('不跨越无定义点，不允许无界取样', () => {
  const result = sweep('角度 = 1\n左 = 1/角度\n右 = 0*角度', {}, '角度', -1, 1, 0.5)
  assert.equal(result.samples[2].relation, null)
  assert.equal(result.switches.length, 0)
  assert.throws(() => sweep('x=1', {}, 'x', 0, 10000, 1))
})
test('只替换选中的旧前提，其他项留在原先的条件里', () => {
  const text = singleChange('固定带宽，采样率 2 kHz。', '降低带宽，采样率 10 kHz。', 1, 1)
  assert.match(text, /固定带宽/)
  assert.match(text, /2 kHz/)
  assert.match(text, /10 kHz/)
  assert.ok(!text.includes('降低带宽'))
  assert.equal(singleChange('', '新条件', 0, 0), '')
})
