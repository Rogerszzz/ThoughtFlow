// 演练只含虚构的提问、他人说法、测量与新情境，不包含替体验者写的判断。
import { join } from 'node:path'
import { createNew, plain, utf8 } from './disk.mjs'
import { openLibrary } from './library.mjs'
import { localStamp } from './format.mjs'

const cases = [
  {
    label: '运动控制',
    question: '动作结束得更早，下一步就一定能开始得更早吗？',
    observations: [
      ['context', '试验台把“允许启动”定义为本轴已经稳定。两种运动从同一时刻开始。'],
      [
        'given',
        '两种方案都从零时刻开始，下一步须等本轴稳定。甲运动 80 ms，再等 35 ms 稳定。乙运动 95 ms，再等 8 ms 稳定。',
      ],
      [
        'open',
        '评审会上有人说：“按运动时间选就好，甲结束得早。” 这是一种说法，还没有用下一步的启动时刻核对。',
      ],
      [
        'related',
        '把两次等待写入同一组算式。原始记录：`试验/虚构滑台/同起点-07.csv`\n\n```calc\n# 结果单位：ms\n等待 = 0  # 单位：ms\n甲 = max(80 + 35, 等待)\n乙 = max(95 + 8, 等待)\n```',
      ],
    ],
    change: '下一步还要等另一根轴，它到 120 ms 才准备好。',
  },
  {
    label: '团队交流',
    question: '每周交流是不是都需要准备一个新主题？',
    observations: [
      ['context', '过去四周一直是原来的五个人，交流的目标是让大家能独立复现上次的排障过程。'],
      ['related', '周会上沿用旧案例，换另一个人画出故障链。会后有两个人独立复现。'],
      ['open', '一位同事觉得，如果每周都讲新主题，大家会更愿意参加。这次没统计到场率。'],
    ],
    change: '下周有三位新人参加，目标改为让他们能独立完成第一次交接。',
  },
  {
    label: '个人学习',
    question: '看懂一本书的例题，能说明我会独立建模了吗？',
    observations: [
      ['context', '看着电路图，我能跟着例题算出时间常数 $\\tau=RC$。'],
      ['related', '合上书，换成一个热传导问题，我没能写出储能项。'],
      ['open', '想试试先画能量流向，再写守恒关系。'],
    ],
    change: '只给出一条降温曲线，不再提供等效电路图。',
  },
]
function offset(today, days, index) {
  return new Date(
    today.getFullYear(),
    today.getMonth(),
    today.getDate() - days,
    9 + index * 3,
    16 + index * 5
  )
}
export async function example(root, clock = () => new Date()) {
  const folder = join(root, 'demo')
  const lib = await openLibrary(folder, 'demo', clock)
  const marker = join(folder, '演练.json')
  if (await plain(marker)) {
    lib.scenarios = JSON.parse(await utf8(marker))
    return lib
  }
  const today = clock()
  // 稳定的演示库内部编号使首次生成中断后重启可重试。
  const key = (i, n) => `68549f6d-8ffb-482a-b${i}22-0000000000${String(n).padStart(2, '0')}`
  const scenarios = []
  for (const [index, scenario] of cases.entries()) {
    const { label, question, observations, change } = scenario
    lib.clock = () => offset(today, 21, index)
    const first = await lib.record({ id: key(index, 0), text: question })
    for (const [i, [role, text]] of observations.entries()) {
      lib.clock = () => offset(today, 15 - i * 2, index)
      await lib.record({ id: key(index, i + 1), text, role, ref: first.id, rev: first.rev })
    }
    scenarios.push({
      label,
      id: first.id,
      change,
      start: first.at.slice(0, 10),
      end: localStamp(today).slice(0, 10),
    })
  }
  lib.clock = clock
  lib.scenarios = scenarios
  await createNew(marker, JSON.stringify(scenarios, null, 2) + '\n')
  return lib
}
